import json
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from src.schema.api.paper_insights import (
    BenchmarkInsight,
    GeneratedPaperInsights,
    PaperInsightsData,
)
from src.services.paper_insights import (
    PaperInsightsExtractor,
    extract_code_repositories,
    extract_huggingface_links,
)


def test_extract_code_repositories_canonicalizes_tex_links():
    source = r"""
    Official implementation: \url{https://github.com/acme/transformer.git}.
    Hugging Face model: https://huggingface.co/acme/model/blob/main/config.json,
    See also github.com/acme/transformer/tree/main/src.
    """

    repositories = extract_code_repositories(source)

    assert [repository.url for repository in repositories] == [
        "https://github.com/acme/transformer",
    ]
    assert repositories[0].is_official is True
    assert repositories[0].stars is None

    links = extract_huggingface_links(source)
    assert [(link.type, link.id) for link in links] == [("model", "acme/model")]
    assert links[0].url == "https://huggingface.co/acme/model"


def test_extract_huggingface_links_canonicalizes_artifact_types_and_subpaths():
    source = """
    Model https://huggingface.co/acme/model/blob/main/config.json,
    dataset huggingface.co/datasets/acme/corpus/viewer/default/train.
    Space https://huggingface.co/spaces/acme/demo?duplicate=1
    """

    links = extract_huggingface_links(source)

    assert [(link.type, link.id) for link in links] == [
        ("model", "acme/model"),
        ("dataset", "acme/corpus"),
        ("space", "acme/demo"),
    ]
    assert links[1].url == "https://huggingface.co/datasets/acme/corpus"


def generated_payload():
    return {
        "triage": {
            "problem": "Long-context retrieval",
            "core_delta": "A sparse attention method",
            "main_result": "Improves reported recall",
            "limitations": ["Requires index construction"],
        },
        "methods": ["Sparse attention"],
        "benchmarks": [],
        "reproducibility_specs": {
            "model_parameters": None,
            "datasets": ["Dataset A"],
            "compute_hardware": None,
            "hyperparameters": {},
        },
        "key_equations": [],
    }


@pytest.mark.asyncio
async def test_extractor_uses_and_validates_structured_output_schema():
    llm_client = AsyncMock()
    llm_client.generate.return_value = {"response": json.dumps(generated_payload())}
    extractor = PaperInsightsExtractor(llm_client, github_enrichment=False)

    insights = await extractor.extract(
        title="A paper",
        abstract="An abstract",
        raw_text=r"The code is at https://github.com/acme/project. We define $$x = y$$.",
    )

    assert insights.triage.problem == "Long-context retrieval"
    assert insights.code_repositories[0].url == "https://github.com/acme/project"
    assert insights.methods == ["Sparse attention"]
    assert llm_client.generate.call_args.kwargs["format"] == GeneratedPaperInsights.model_json_schema()
    assert PaperInsightsData.model_validate(insights.model_dump())


@pytest.mark.asyncio
async def test_extractor_rejects_malformed_structured_output():
    llm_client = AsyncMock()
    llm_client.generate.return_value = {"response": json.dumps({"triage": []})}
    extractor = PaperInsightsExtractor(llm_client, github_enrichment=False)

    with pytest.raises(ValidationError):
        await extractor.extract(title="A paper", abstract="An abstract")


def test_benchmark_insight_infers_lower_is_better_direction_and_numeric_value():
    benchmark = BenchmarkInsight(
        task="Language modeling",
        dataset="WikiText",
        metric="Perplexity",
        score="12.3",
        numeric_value=12.3,
        higher_is_better=None,
    )

    assert benchmark.numeric_value == 12.3
    assert benchmark.higher_is_better is False

@pytest.mark.asyncio
async def test_training_comparison_and_standard_math_in_long_paper():
    training = "On Dataset A we trained on 8 NVIDIA P100 GPUs with 65M and 213M parameters. Dropout was 0.1."
    comparison = "Dataset A translation BLEU: previous best 27.3 versus our model 28.4."
    payload = generated_payload()
    payload.update(
        benchmarks=[dict(task="translation", dataset="Dataset A", metric="BLEU", score="28.4", baseline_score="27.3")],
        reproducibility_specs=dict(datasets=["Dataset A"], model_parameters="65M and 213M parameters",
                                   compute_hardware="8 NVIDIA P100 GPUs", hyperparameters={"Dropout": "0.1"}),
        key_equations=[dict(name="Attention", explanation="Representation sizes.",
                           latex=r"\frac{\dmodel}{\sqrt{\dk}} + \dv + \myvector",
                           symbols=[dict(symbol=r"\dmodel", meaning="representation size")])],
    )
    client = AsyncMock()
    client.generate.return_value = {"response": json.dumps(payload)}
    text = ("intro " * 6000) + training + (" middle " * 2500) + comparison + (" end " * 3000)
    result = await PaperInsightsExtractor(client, github_enrichment=False).extract(title="Model", abstract="", raw_text=text)
    prompt = client.generate.call_args.kwargs["prompt"]
    assert training in prompt and comparison in prompt
    assert result.reproducibility_specs.model_dump() == payload["reproducibility_specs"]
    assert result.benchmarks[0].baseline_score == "27.3"
    eq = result.key_equations[0]
    assert eq.latex == r"\frac{d_{\text{model}}}{\sqrt{d_{k}}} + d_{v} + \mathrm{myvector}"
    assert eq.symbols[0].symbol == r"d_{\text{model}}"


@pytest.mark.asyncio
async def test_absent_training_facts_and_unreported_baseline_remain_empty():
    payload = generated_payload()
    payload["reproducibility_specs"].update(compute_hardware="4 GPUs", hyperparameters={"lr": "0.3"})
    payload["benchmarks"] = [dict(task="analysis", dataset="X", metric="error", score="0.2")]
    client = AsyncMock()
    client.generate.return_value = {"response": payload}
    result = await PaperInsightsExtractor(client, github_enrichment=False).extract(
        title="Analysis", abstract="The bound on X has error 0.2."
    )
    assert result.reproducibility_specs.model_dump() == {
        "datasets": [], "compute_hardware": None, "hyperparameters": {}, "model_parameters": None
    }
    assert result.benchmarks[0].baseline_score is None


@pytest.mark.asyncio
async def test_literal_recovery_for_model_omissions():
    payload = generated_payload()
    payload["benchmarks"] = [dict(task="retrieval", dataset="Dataset A", metric="recall", score="75.2")]
    llm = AsyncMock()
    llm.generate.return_value = {"response": payload}
    result = await PaperInsightsExtractor(llm, github_enrichment=False).extract(
        title="Evaluation", abstract="", raw_text=(
            "We trained on 4 NVIDIA A100 GPUs. Our model has 18 million parameters.\n"
            "Dataset A recall: baseline 70.3 versus our model 75.2."
        )
    )
    assert result.reproducibility_specs.compute_hardware == "4 NVIDIA A100 GPUs"
    assert result.reproducibility_specs.model_parameters == "18 million parameters"
    assert result.benchmarks[0].baseline_score == "70.3"


def test_table_baseline_requires_unambiguous_matching_row():
    from src.services.paper_insights.extractor import explicit_baseline

    benchmark = BenchmarkInsight(task="retrieval", dataset="A", metric="recall", score="75.2")
    table = "| Dataset | Metric | Baseline | Ours |\n|---|---|---|---|\n| B | recall | 95 | 75.2 |\n"
    assert explicit_baseline(benchmark, table) is None
    table += "| A | recall | 70.3 | 75.2 |\n"
    assert explicit_baseline(benchmark, table) == "70.3"
    assert explicit_baseline(benchmark, table + "| A | recall | 61.2 | 75.2 |") is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("source", "score", "numeric", "expected"), [
    ("94.20%", "94.2%", 0.942, 94.2),
    ("94.20%", "0.9420", 94.2, 0.942),
    ("0.942", "94.20%", None, 94.2),
    ("94.20 ± 0.30%", "94.2% +/- 0.3%", None, 94.2),
    (r"0.942 \pm 0.003", "94.2 ± 0.3%", 0.942, 94.2),
    ("−0.0200", "-0.02", None, -0.02),
])
async def test_benchmark_measurement_normalization(source, score, numeric, expected):
    payload = generated_payload()
    payload["benchmarks"] = [dict(task="retrieval", dataset="A", metric="recall", score=score, numeric_value=numeric)]
    llm = AsyncMock()
    llm.generate.return_value = {"response": json.dumps(payload)}
    insights = await PaperInsightsExtractor(llm, github_enrichment=False).extract(
        title="Evaluation", abstract=f"Recall on A was {source}."
    )
    row, = insights.benchmarks
    assert row.numeric_value == expected
    assert row.score == score


@pytest.mark.asyncio
async def test_drop_only_invalid_rows_and_preserve_insight(caplog):
    good = dict(task="retrieval", dataset="Dataset A", metric="recall", score="94.2%", baseline_score="90.00%")
    payload = generated_payload()
    payload["key_equations"] = [dict(name="identity", latex="x=x", explanation="Identity", symbols=[])]
    payload["benchmarks"] = [
        {**good, "score": "99%"}, good, {**good, "numeric_value": 12},
        {**good, "score": "94.2 ± 0.2%"}, {**good, "baseline_score": "98.2%"}, {"dataset": "incomplete"},
        {**good, "score": "80 ± 0.003%"},
    ]
    llm = AsyncMock()
    llm.generate.return_value = {"response": payload}
    result = await PaperInsightsExtractor(llm, github_enrichment=False).extract(
        title="Results", abstract="Dataset A recall was 94.2%, versus 90%. Other tests reported 0.2% and 0.80 ± 0.003."
    )
    benchmark, = result.benchmarks
    assert (benchmark.score, benchmark.baseline_score, benchmark.numeric_value) == ("94.2%", "90.00%", 94.2)
    assert result.triage.model_dump() == payload["triage"]
    assert result.methods == payload["methods"]
    assert result.key_equations[0].latex == "x=x"
    assert result.reproducibility_specs.datasets == ["Dataset A"]
    assert sum("Dropping benchmark" in record.message for record in caplog.records) == 6
