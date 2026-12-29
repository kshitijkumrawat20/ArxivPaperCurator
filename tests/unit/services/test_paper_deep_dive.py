import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.schema.api.deep_dive import PaperDeepDiveRequest
from src.services.paper_deep_dive import (
    PROMPT_VERSION,
    PaperDeepDiveGenerationUnavailableError,
    PaperDeepDiveGenerationTimeoutError,
    PaperDeepDiveInsufficientEvidenceError,
    PaperDeepDiveNotFoundError,
    PaperDeepDiveNotPreparedError,
    PaperDeepDiveService,
)


ARXIV_ID = "1706.03762v7"
EXCERPT = "The method uses attention over learned representations."


def generated_brief(*, valid_ref=True, unknowns=True):
    return {
        "executive_summary": "The paper studies attention.",
        "problem_statement": "How to represent sequence context.",
        "key_contributions": ["It proposes an attention mechanism."],
        "methodology": "Attention is applied over learned representations.",
        "experimental_results": "Unavailable from the retrieved paper evidence." if unknowns else "Reported result.",
        "author_stated_limitations": [],
        "system_inferred_caveats": [],
        "implementation_details": "Unavailable from the retrieved paper evidence.",
        "practical_engineering_takeaways": [
            {"takeaway": "Consider attention for sequence context.", "basis": "engineering_inference"}
        ],
        "evidence_references": [{
            "chunk_id": "chunk-1" if valid_ref else "not-retrieved",
            "section_name": "Method",
            "excerpt": EXCERPT if valid_ref else "Invented excerpt",
        }],
        "information_gaps": [],
    }


def make_service(*, hits=None, raw_text="full text", existing_brief=None, generation_timeout_seconds=75):
    paper_repo = MagicMock()
    paper_repo.get_by_arxiv_id.return_value = SimpleNamespace(raw_text=raw_text, pdf_url=f"https://arxiv.org/pdf/{ARXIV_ID}.pdf")
    brief_repo = MagicMock()
    brief_repo.get_compatible.return_value = existing_brief
    opensearch = MagicMock()
    opensearch.get_chunks_by_paper.return_value = [{"chunk_id": "probe"}]
    opensearch.search_unified.return_value = {
        "hits": hits if hits is not None else [{
            "arxiv_id": ARXIV_ID, "chunk_id": "chunk-1", "section_title": "Method", "chunk_text": EXCERPT,
        }]
    }
    embeddings = MagicMock()
    embeddings.embed_query = AsyncMock(return_value=[0.1, 0.2])
    ollama = MagicMock()
    ollama.generate = AsyncMock(return_value={"response": json.dumps(generated_brief())})
    settings = SimpleNamespace(selected_llm_model="configured-model", deep_dive=SimpleNamespace(
        max_chunks=10,
        max_prompt_chars=12000,
        max_chunk_chars=5000,
        generation_timeout_seconds=generation_timeout_seconds,
    ))
    service = PaperDeepDiveService(paper_repo, brief_repo, opensearch, embeddings, ollama, settings)
    return service, paper_repo, brief_repo, opensearch, embeddings, ollama


@pytest.mark.asyncio
async def test_retrieval_and_generation_are_exact_paper_scoped_and_structured():
    service, _, brief_repo, opensearch, embeddings, ollama = make_service()

    result = await service.generate(
        ARXIV_ID, PaperDeepDiveRequest(model="model-x", top_k=4, use_hybrid=True)
    )

    assert opensearch.search_unified.call_args.kwargs["arxiv_id"] == ARXIV_ID
    assert opensearch.search_unified.call_args.kwargs["size"] == 4
    assert opensearch.search_unified.call_args.kwargs["use_hybrid"] is True
    embeddings.embed_query.assert_awaited_once()
    assert ollama.generate.call_args.kwargs["model"] == "configured-model"
    assert ollama.generate.call_args.kwargs["format"]
    assert result.retrieval_mode == "hybrid"
    assert result.brief.evidence_references[0].chunk_id == "chunk-1"
    assert result.brief.evidence_references[0].excerpt == EXCERPT
    assert result.brief.experimental_results.startswith("Unavailable")
    assert result.prompt_version == PROMPT_VERSION and result.cached is False
    cache_key = brief_repo.get_compatible.call_args.kwargs
    assert cache_key["arxiv_id"] == ARXIV_ID
    assert cache_key["model"] == "configured-model"
    assert cache_key["prompt_version"] == PROMPT_VERSION
    assert cache_key["retrieval_mode"] == "hybrid" and cache_key["top_k"] == 4
    assert len(cache_key["evidence_hash"]) == 64
    brief_repo.save.assert_called_once()


@pytest.mark.asyncio
async def test_foreign_search_hits_are_discarded_and_no_global_fallback_occurs():
    service, _, brief_repo, opensearch, _, ollama = make_service(hits=[{
        "arxiv_id": "1801.00001v1", "chunk_id": "foreign", "chunk_text": "other paper evidence",
    }])

    with pytest.raises(PaperDeepDiveInsufficientEvidenceError):
        await service.generate(ARXIV_ID, PaperDeepDiveRequest(use_hybrid=False))

    assert opensearch.search_unified.call_args.kwargs["arxiv_id"] == ARXIV_ID
    assert opensearch.search_unified.call_args.kwargs["use_hybrid"] is False
    ollama.generate.assert_not_awaited()
    brief_repo.save.assert_not_called()


@pytest.mark.asyncio
async def test_invalid_references_reject_brief_and_skip_credit(monkeypatch):
    from contextlib import contextmanager
    from src import dependencies

    service, _, repo, _, _, llm = make_service()
    llm.generate.return_value = {"response": json.dumps(generated_brief(valid_ref=False))}
    monkeypatch.setattr(dependencies, "get_database", MagicMock())
    monkeypatch.setattr(dependencies, "_available_credit", MagicMock())
    debit = MagicMock()
    monkeypatch.setattr(dependencies, "deduct_user_credit", debit)
    with pytest.raises(PaperDeepDiveGenerationUnavailableError):
        with contextmanager(dependencies.consume_user_credit)(MagicMock(), MagicMock()):
            await service.generate(ARXIV_ID, PaperDeepDiveRequest())
    debit.assert_not_called()
    repo.save.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [{}, {"properties": {"executive_summary": {}}},
                                 {"executive_summary": "Unavailable", "evidence_references": []},
                                 {**generated_brief(), "executive_summary": "Unavailable"},
                                 {**generated_brief(), "evidence_references": []}])
async def test_degraded_cache_and_generation_are_rejected(bad):
    service, _, repo, _, _, llm = make_service(existing_brief=SimpleNamespace(content=bad))
    llm.generate.return_value = {"response": bad}
    with pytest.raises(PaperDeepDiveGenerationUnavailableError):
        await service.generate(ARXIV_ID, PaperDeepDiveRequest())
    repo.save.assert_not_called()
    llm.generate.return_value = {"response": generated_brief()}
    assert not (await service.generate(ARXIV_ID, PaperDeepDiveRequest())).cached
    repo.save.assert_called_once()


@pytest.mark.asyncio
async def test_nova_fenced_brief_uses_source_ids_sections_and_whitespace():
    service, _, repo, _, _, llm = make_service()
    data = generated_brief()
    data["evidence_references"][0].update(chunk_id="E1", section_name="Methods",
                                          excerpt=EXCERPT.replace("uses attention", "uses  attention"))
    llm.generate.return_value = {"response": "```json\n" + json.dumps({"brief": data}) + "\n```"}
    result = await service.generate(ARXIV_ID, PaperDeepDiveRequest())
    assert result.brief.executive_summary == data["executive_summary"]
    ref, = result.brief.evidence_references
    assert (ref.chunk_id, ref.section_name, ref.excerpt) == ("chunk-1", "Method", EXCERPT)
    chunk, = result.evidence_chunks
    assert chunk.chunk_id == ref.chunk_id and ref.excerpt in chunk.chunk_text
    assert repo.save.call_args.kwargs["content"]["evidence_references"] == [ref.model_dump()]


@pytest.mark.asyncio
async def test_compatible_stored_brief_is_reused_without_generation():
    stored = SimpleNamespace(content=generated_brief())
    service, _, brief_repo, _, _, ollama = make_service(existing_brief=stored)

    result = await service.generate(ARXIV_ID, PaperDeepDiveRequest(use_hybrid=False))

    assert result.cached is True
    ollama.generate.assert_not_awaited()
    brief_repo.save.assert_not_called()


@pytest.mark.asyncio
async def test_generation_failure_is_not_persisted():
    service, _, brief_repo, _, _, ollama = make_service()
    ollama.generate.side_effect = RuntimeError("offline")

    with pytest.raises(PaperDeepDiveGenerationUnavailableError):
        await service.generate(ARXIV_ID, PaperDeepDiveRequest(use_hybrid=False))

    brief_repo.save.assert_not_called()


@pytest.mark.asyncio
async def test_generation_timeout_is_bounded_and_not_persisted():
    service, _, brief_repo, _, _, ollama = make_service(generation_timeout_seconds=0.01)

    async def slow_generate(**_kwargs):
        await asyncio.sleep(1)

    ollama.generate.side_effect = slow_generate

    with pytest.raises(PaperDeepDiveGenerationTimeoutError, match="time limit"):
        await service.generate(ARXIV_ID, PaperDeepDiveRequest(use_hybrid=False))

    brief_repo.save.assert_not_called()


@pytest.mark.asyncio
async def test_missing_and_unprepared_papers_are_distinct():
    missing, repo, *_ = make_service()
    repo.get_by_arxiv_id.return_value = None
    with pytest.raises(PaperDeepDiveNotFoundError):
        await missing.generate(ARXIV_ID, PaperDeepDiveRequest())

    unprepared, repo, *_ = make_service(raw_text=None)
    with pytest.raises(PaperDeepDiveNotPreparedError):
        await unprepared.generate(ARXIV_ID, PaperDeepDiveRequest())


@pytest.mark.asyncio
async def test_nova_converse_content_blocks_reach_brief_parser(monkeypatch):
    from src.config import Settings
    from src.services.llm.bedrock import BedrockClient

    for key, value in {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
                       "AWS_EC2_METADATA_DISABLED": "true", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(key, value)
    client = BedrockClient(Settings())
    sdk = client.get_langchain_model().model.client
    sdk_call = MagicMock(return_value={
        "output": {"message": {"role": "assistant", "content": [
            {"text": "\x60\x60\x60json\n"}, {"text": json.dumps(generated_brief()) + "\n\x60\x60\x60"}]}},
        "stopReason": "end_turn", "usage": {"inputTokens": 150, "outputTokens": 100, "totalTokens": 250},
    })
    monkeypatch.setattr(sdk, "converse", sdk_call)
    service, _, repo, *_ = make_service()
    service.ollama_client = client
    result = await service.generate(ARXIV_ID, PaperDeepDiveRequest())
    assert result.brief.evidence_references[0].excerpt == EXCERPT
    assert sdk_call.call_args.kwargs["modelId"] == client.default_model
    repo.save.assert_called_once()


@pytest.mark.asyncio
async def test_saved_brief_get_and_repeat_post_skip_credit_admission(monkeypatch):
    from src.routers import paper
    service, _, repo, _, _, _ = make_service()
    result = await service.generate(ARXIV_ID, PaperDeepDiveRequest())
    repo.latest.return_value = SimpleNamespace(content=repo.save.call_args.kwargs["content"],
                                               model=result.model, retrieval_mode=result.retrieval_mode)
    monkeypatch.setattr(paper, "PaperBriefRepository", lambda db: repo)
    admission = MagicMock()
    monkeypatch.setattr(paper, "credit_on_success", admission)
    restored = paper.cached_deep_dive(ARXIV_ID, MagicMock())
    repeated = await paper.paper_deep_dive(ARXIV_ID, PaperDeepDiveRequest(), MagicMock(), MagicMock(),
                                           MagicMock(), MagicMock(), MagicMock(), MagicMock(), service.settings)
    assert restored.cached and repeated == restored
    assert restored.evidence_chunks == result.evidence_chunks
    admission.assert_not_called()
