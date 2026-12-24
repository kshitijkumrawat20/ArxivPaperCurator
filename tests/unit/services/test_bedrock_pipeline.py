from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from botocore.exceptions import ClientError
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src import config, dependencies
from src.models.insight_backfill import InsightBackfillItem
from src.models.paper import Paper
from src.models.paper_insight import PaperInsight
from src.services.agents.nodes.generate_answer_node import ainvoke_generate_answer_step
from src.services.llm.bedrock import BedrockClient
from src.services.llm.throttle import LimitedModel
from src.services.paper_insights import PaperInsightsExtractor
from tools.backfill_paper_insights import run
from datetime import datetime, timezone


def test_code_selects_provider_and_models(monkeypatch):
    for key in ("LLM_PROVIDER", "LLM_MODEL", "INSIGHT_MODEL", "OLLAMA_MODEL"):
        monkeypatch.setenv(key, "stale")
    settings = config.Settings()
    for provider, (interactive, bulk) in config.GENERATION_MODELS.items():
        monkeypatch.setattr(config, "ACTIVE_LLM_PROVIDER", provider)
        assert (settings.llm_provider, settings.selected_llm_model, settings.insight_model) == (provider, interactive, bulk)


@pytest.mark.asyncio
async def test_converse_and_stream_at_sdk_boundary(monkeypatch):
    for name, value in {"AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "testing",
                        "AWS_SECRET_ACCESS_KEY": "testing", "AWS_EC2_METADATA_DISABLED": "true"}.items():
        monkeypatch.setenv(name, value)
    client = BedrockClient(config.Settings())
    sdk = client.get_langchain_model().model.client
    call = MagicMock(return_value={"output": {"message": {"role": "assistant", "content": [{"text": "{}"}]}},
                     "usage": {"inputTokens": 3, "outputTokens": 1, "totalTokens": 4}, "stopReason": "end_turn"})
    monkeypatch.setattr(sdk, "converse", call)
    response = await client.generate(None, "extract", format={"type": "object"})
    assert response["response"] == "{}" and response["usage_metadata"]["total_tokens"] == 4
    assert call.call_args.kwargs["modelId"] == client.default_model
    assert "JSON schema" in str(call.call_args.kwargs["messages"])
    stream = MagicMock(return_value={"stream": [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "answer"}}},
        {"contentBlockStop": {"contentBlockIndex": 0}},
        {"messageStop": {"stopReason": "end_turn"}}]})
    monkeypatch.setattr(sdk, "converse_stream", stream)
    assert [item["response"] async for item in client.generate_stream(None, "hello")] == ["answer", ""]
    stream.assert_called_once()


@pytest.mark.asyncio
async def test_throttled_provider_recovers_with_bounded_backoff(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr("src.services.llm.throttle.asyncio.sleep", sleep)
    exc = ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse")
    model = SimpleNamespace(ainvoke=AsyncMock(side_effect=[exc, exc, "ok"]))
    assert await LimitedModel(model).ainvoke("prompt") == "ok"
    first, second = [call.args[0] for call in sleep.await_args_list]
    assert 1 <= first <= 2 and 2 <= second <= 4
    model.ainvoke.side_effect = [exc, exc, exc]
    with pytest.raises(ClientError):
        await LimitedModel(model).ainvoke("prompt")


def test_failure_skips_credit_debit(monkeypatch):
    monkeypatch.setattr(dependencies, "get_database", MagicMock())
    monkeypatch.setattr(dependencies, "_available_credit", MagicMock())
    debit = MagicMock()
    monkeypatch.setattr(dependencies, "deduct_user_credit", debit)
    credit = dependencies.consume_user_credit(MagicMock(), MagicMock())
    next(credit)
    with pytest.raises(ValueError):
        credit.throw(ValueError("Invalid model output"))
    debit.assert_not_called()
    list(dependencies.consume_user_credit(MagicMock(), MagicMock()))
    debit.assert_called_once()


@pytest.mark.asyncio
async def test_answer_without_tracing():
    llm = MagicMock()
    llm.get_langchain_model.return_value.ainvoke = AsyncMock(return_value=AIMessage(content="answer"))
    context = SimpleNamespace(langfuse_enabled=False, ollama_client=llm, model_name="model", temperature=0)
    result = await ainvoke_generate_answer_step({"messages": [HumanMessage(content="question")]}, SimpleNamespace(context=context))
    assert result["messages"][0].content == "answer"


@pytest.mark.asyncio
async def test_evidence_and_resumable_backfill():
    engine = create_engine("sqlite://")
    Paper.__table__.metadata.create_all(engine, tables=[Paper.__table__, PaperInsight.__table__, InsightBackfillItem.__table__])
    evidence = "Evaluation on corpus X: recall was 89.4% versus 76.2%."
    with Session(engine) as db:
        db.add(Paper(arxiv_id="2401.00001", title="Evaluation", abstract="Abstract", authors=[], categories=[],
                     pdf_url="https://arxiv.org/pdf/2401.00001", published_date=datetime.now(timezone.utc),
                     pdf_processed=True, raw_text="Introduction. " * 4000 + evidence))
        db.commit()
    result = {"triage": {"problem": "Improve recall"}, "benchmarks": [
        {"task": "retrieval", "dataset": "X", "metric": "recall", "score": "89.4%", "baseline_score": "76.2%"}]}
    llm = SimpleNamespace(generate=AsyncMock(return_value={"response": result}))
    extractor = PaperInsightsExtractor(llm, github_enrichment=False)
    args = dict(job="one", mode="force", limit=1, delay=0)
    assert (await run(engine, None, dry_run=True, **args))["missing"] == 1
    counts = await run(engine, extractor, dry_run=False, **args)
    assert counts["saved"] == 1
    assert evidence in llm.generate.call_args.kwargs["prompt"]
    assert (await run(engine, extractor, dry_run=False, **args))["attempted"] == 0
    result["benchmarks"][0]["score"] = "97.6%"
    args["job"] = "two"
    assert (await run(engine, extractor, dry_run=False, **args))["errors"] == 1
    with Session(engine) as db:
        assert db.query(PaperInsight).one().benchmarks[0]["score"] == "89.4%"
    result["benchmarks"] = []
    assert (await run(engine, extractor, dry_run=False, **args))["saved"] == 1
    assert (await run(engine, extractor, dry_run=False, **args))["attempted"] == 0
    engine.dispose()

def test_incomplete_legacy_benchmark_preserves_its_valid_sibling():
    from src.schema.api.paper_insights import stored_benchmarks

    complete = {"task": "retrieval", "dataset": "X", "metric": "recall", "score": "0"}
    assert [row.score for row in stored_benchmarks([{"task": "old"}, complete])] == ["0"]

@pytest.mark.asyncio
async def test_interrupted_stream_is_not_replayed():
    attempts = []
    async def stream(_prompt):
        attempts.append(1)
        yield "first"
        raise TimeoutError()

    iterator = LimitedModel(SimpleNamespace(astream=stream)).astream("prompt")
    assert await anext(iterator) == "first"
    with pytest.raises(TimeoutError):
        await anext(iterator)
    assert len(attempts) == 1
