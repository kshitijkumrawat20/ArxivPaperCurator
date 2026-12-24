import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.dependencies import get_current_user, get_db_session, get_opensearch_client, get_settings
from src.routers.paper import router
from src.schema.api.paper_insights import (
    PaperInsightsData,
    InsightSummary,
    TaskBenchmarkGroup,
    TaskBenchmarkResult,
    TasksSummaryResponse,
)


@pytest.mark.asyncio
async def test_get_paper_insights_returns_cached_data_and_defaults_null_fields():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(user_id="test-user")
    app.dependency_overrides[get_db_session] = lambda: object()
    record = SimpleNamespace(
        triage={"problem": "A problem", "core_delta": "A delta", "main_result": "A result", "limitations": []},
        code_repositories=None,
        benchmarks=None,
        reproducibility_specs=None,
        key_equations=None,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    with patch(
        "src.routers.paper.PaperInsightRepository.get_by_arxiv_id",
        return_value=record,
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/api/v1/papers/2401.12345v1/insights")

    assert response.status_code == 200
    data = response.json()
    assert data["arxiv_id"] == "2401.12345v1"
    assert data["triage"]["problem"] == "A problem"
    assert data["code_repositories"] == []
    assert data["benchmarks"] == []
    assert data["reproducibility_specs"]["datasets"] == []
    assert data["key_equations"] == []
    assert data["methods"] == []
    assert data["huggingface_links"] == []


@pytest.mark.asyncio
async def test_generate_paper_insights_returns_and_persists_structured_data():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(user_id="test-user")
    app.dependency_overrides[get_db_session] = lambda: object()
    app.dependency_overrides[get_settings] = lambda: SimpleNamespace(
        selected_llm_model="test-model",
        deep_dive=SimpleNamespace(generation_timeout_seconds=5),
    )
    app.state.settings = SimpleNamespace(
        rate_limit=SimpleNamespace(enabled=False),
    )
    app.state.llm_client = object()
    paper = SimpleNamespace(
        title="A paper",
        abstract="An abstract",
        raw_text="Full paper text",
        sections=[],
    )
    insights = PaperInsightsData(
        triage={"problem": "A problem", "core_delta": "A delta", "main_result": "A result"},
    )
    record = SimpleNamespace(
        triage=insights.triage.model_dump(),
        code_repositories=[],
        benchmarks=[],
        reproducibility_specs=insights.reproducibility_specs.model_dump(),
        key_equations=[],
        created_at=None,
        updated_at=None,
    )
    with (
        patch("src.routers.paper.PaperRepository.get_by_arxiv_id", return_value=paper),
        patch("src.routers.paper.PaperInsightRepository.get_by_arxiv_id", return_value=None),
        patch("src.routers.paper.PaperInsightRepository.save", return_value=record) as save,
        patch("src.routers.paper.PaperInsightsExtractor.extract", return_value=insights) as extract,
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.post("/api/v1/papers/2401.12345v1/insights/generate")

    assert response.status_code == 200
    assert response.json()["triage"]["main_result"] == "A result"
    assert response.json()["methods"] == []
    assert response.json()["huggingface_links"] == []
    extract.assert_awaited_once()
    save.assert_called_once()


@pytest.mark.asyncio
async def test_concurrent_generate_requests_share_one_generation():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(user_id="test-user")
    app.dependency_overrides[get_db_session] = lambda: object()
    app.dependency_overrides[get_settings] = lambda: SimpleNamespace(
        selected_llm_model="test-model",
        deep_dive=SimpleNamespace(generation_timeout_seconds=5),
    )
    app.state.settings = SimpleNamespace(rate_limit=SimpleNamespace(enabled=False))
    app.state.llm_client = object()
    paper = SimpleNamespace(title="A paper", abstract="An abstract", raw_text="Parsed paper", sections=[])
    insights = PaperInsightsData(triage={"problem": "A problem"})
    record = SimpleNamespace(
        triage=insights.triage.model_dump(),
        code_repositories=[],
        benchmarks=[],
        reproducibility_specs=insights.reproducibility_specs.model_dump(),
        key_equations=[],
        created_at=None,
        updated_at=None,
    )
    cache_reads = 0

    def cached_after_first_generation(_arxiv_id):
        nonlocal cache_reads
        cache_reads += 1
        return None if cache_reads == 1 else record

    async def generate_once(**_kwargs):
        await asyncio.sleep(0.02)
        return insights

    with (
        patch("src.routers.paper.PaperRepository.get_by_arxiv_id", return_value=paper),
        patch(
            "src.routers.paper.PaperInsightRepository.get_by_arxiv_id",
            side_effect=cached_after_first_generation,
        ),
        patch("src.routers.paper.PaperInsightRepository.save", return_value=record),
        patch(
            "src.routers.paper.PaperInsightsExtractor.extract",
            new=AsyncMock(side_effect=generate_once),
        ) as extract,
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            responses = await asyncio.gather(
                client.post("/api/v1/papers/2401.98765v1/insights/generate"),
                client.post("/api/v1/papers/2401.98765v1/insights/generate"),
            )

    assert [response.status_code for response in responses] == [200, 200]
    extract.assert_awaited_once()


@pytest.mark.asyncio
async def test_discover_response_uses_batch_insight_summaries():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(user_id="test-user")
    app.dependency_overrides[get_db_session] = lambda: object()
    app.dependency_overrides[get_opensearch_client] = lambda: object()
    summary = InsightSummary(
        has_code=True,
        top_repo="https://github.com/acme/paper",
        huggingface_count=1,
        benchmarks_count=2,
        tldr_problem="A research problem",
        tasks=["Question answering"],
        methods=["LoRA"],
    )
    search_result = {
        "total": 1,
        "hits": [
            {
                "arxiv_id": "2401.10000v1",
                "title": "A paper",
                "abstract": "An abstract",
                "authors": ["A. Author"],
                "categories": ["cs.AI"],
                "published_date": "2024-01-01",
                "pdf_url": "https://arxiv.org/pdf/2401.10000",
                "source_url": "https://arxiv.org/abs/2401.10000",
                "score": 1.0,
            }
        ],
    }
    with (
        patch("src.routers.paper.vote_states", return_value={}),
        patch("src.routers.paper.MetadataDiscoveryService.search", return_value=search_result),
        patch(
            "src.routers.paper.PaperInsightRepository.get_summaries_by_arxiv_ids",
            return_value={"2401.10000v1": summary},
        ) as batch_query,
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/api/v1/papers/discover")

    assert response.status_code == 200
    assert response.json()["papers"][0]["insight_summary"]["methods"] == ["LoRA"]
    batch_query.assert_called_once_with(["2401.10000v1"])


@pytest.mark.asyncio
async def test_tasks_summary_route_returns_grouped_benchmark_results():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(user_id="test-user")
    app.dependency_overrides[get_db_session] = lambda: object()
    summary = TasksSummaryResponse(
        total_groups=1,
        groups=[
            TaskBenchmarkGroup(
                task="Image classification",
                dataset="ImageNet",
                results=[
                    TaskBenchmarkResult(
                        arxiv_id="2401.10000v1",
                        title="A paper",
                        published_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
                        metric="Top-1 accuracy",
                        score="81.4",
                        numeric_value=81.4,
                    )
                ],
            )
        ],
    )
    with patch(
        "src.routers.paper.PaperInsightRepository.get_tasks_summary",
        return_value=summary,
    ):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/api/v1/papers/tasks/summary")

    assert response.status_code == 200
    assert response.json()["groups"][0]["results"][0]["numeric_value"] == 81.4
