from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.dependencies import get_db_session, get_settings
from src.routers.paper import router
from src.schema.api.paper_insights import PaperInsightsData


@pytest.mark.asyncio
async def test_get_paper_insights_returns_cached_data_and_defaults_null_fields():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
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


@pytest.mark.asyncio
async def test_generate_paper_insights_returns_and_persists_structured_data():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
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
    extract.assert_awaited_once()
    save.assert_called_once()
