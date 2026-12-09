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
