import json
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from src.schema.api.paper_insights import GeneratedPaperInsights, PaperInsightsData
from src.services.paper_insights import PaperInsightsExtractor, extract_code_repositories


def test_extract_code_repositories_canonicalizes_tex_links():
    source = r"""
    Official implementation: \url{https://github.com/acme/transformer.git}.
    Hugging Face model: https://huggingface.co/acme/model/blob/main/config.json,
    See also github.com/acme/transformer/tree/main/src.
    """

    repositories = extract_code_repositories(source)

    assert [repository.url for repository in repositories] == [
        "https://github.com/acme/transformer",
        "https://huggingface.co/acme/model",
    ]
    assert repositories[0].is_official is True
    assert repositories[1].owner == "acme"
    assert repositories[1].repo == "model"
    assert repositories[1].stars is None


def generated_payload():
    return {
        "triage": {
            "problem": "Long-context retrieval",
            "core_delta": "A sparse attention method",
            "main_result": "Improves reported recall",
            "limitations": ["Requires index construction"],
        },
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
    assert llm_client.generate.call_args.kwargs["format"] == GeneratedPaperInsights.model_json_schema()
    assert PaperInsightsData.model_validate(insights.model_dump())


@pytest.mark.asyncio
async def test_extractor_rejects_malformed_structured_output():
    llm_client = AsyncMock()
    llm_client.generate.return_value = {"response": json.dumps({"triage": []})}
    extractor = PaperInsightsExtractor(llm_client, github_enrichment=False)

    with pytest.raises(ValidationError):
        await extractor.extract(title="A paper", abstract="An abstract")
