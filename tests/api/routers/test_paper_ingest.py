from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.dependencies import (
    get_arxiv_client,
    get_db_session,
    get_embeddings_service,
    get_opensearch_client,
    get_pdf_parser,
    get_settings,
)
from src.routers.paper import router


def paper(arxiv_id="2401.12345"):
    now = datetime(2024, 1, 1, tzinfo=timezone.utc)
    return SimpleNamespace(
        id=uuid4(),
        arxiv_id=arxiv_id,
        title="A hydrated paper",
        authors=["A. Author"],
        abstract="Abstract",
        categories=["cs.AI"],
        published_date=now,
        pdf_url=f"https://arxiv.org/pdf/{arxiv_id}",
        raw_text="Full text",
        sections=[],
        references=[],
        parser_used="docling",
        parser_metadata={},
        pdf_processed=True,
        pdf_processing_date=now,
        created_at=now,
        updated_at=now,
    )


def app_with_overrides():
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.settings = SimpleNamespace(rate_limit=SimpleNamespace(enabled=False))
    app.dependency_overrides[get_db_session] = lambda: object()
    app.dependency_overrides[get_arxiv_client] = lambda: MagicMock()
    app.dependency_overrides[get_pdf_parser] = lambda: MagicMock()
    app.dependency_overrides[get_embeddings_service] = lambda: MagicMock()
    app.dependency_overrides[get_opensearch_client] = lambda: MagicMock()
    app.dependency_overrides[get_settings] = lambda: SimpleNamespace(
        chunking=SimpleNamespace(chunk_size=600, overlap_size=100, min_chunk_size=100),
        deep_dive=SimpleNamespace(generation_timeout_seconds=75),
        selected_llm_model="test-model",
        arxiv=SimpleNamespace(),
        pdf_parser=SimpleNamespace(),
        rate_limit=SimpleNamespace(enabled=False),
    )
    return app


@pytest.mark.asyncio
async def test_ingest_rejects_invalid_arxiv_id():
    app = app_with_overrides()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/papers/ingest/not-an-id")
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_ingest_returns_already_indexed_without_refetch():
    app = app_with_overrides()
    stored = paper("2401.12345v1")
    opensearch = app.dependency_overrides[get_opensearch_client]()
    opensearch.get_chunks_by_paper.return_value = [{"chunk_index": 0}]

    with (
        patch("src.routers.paper.PaperRepository.get_by_arxiv_id_family", return_value=stored),
        patch("src.routers.paper.make_metadata_fetcher") as make_fetcher,
        patch(
            "src.routers.paper.PaperInsightRepository.get_summaries_by_arxiv_ids",
            return_value={},
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/papers/ingest/2401.12345v1")

    assert response.status_code == 200
    assert response.json()["status"] == "already_indexed"
    make_fetcher.assert_not_called()


@pytest.mark.asyncio
async def test_ingest_fetches_parses_indexes_and_returns_paper():
    app = app_with_overrides()
    stored = paper("2401.12345")
    opensearch = app.dependency_overrides[get_opensearch_client]()
    fetcher = SimpleNamespace(
        fetch_and_process_papers=AsyncMock(return_value={"arxiv_ids": ["2401.12345"]})
    )

    with (
        patch(
            "src.routers.paper.PaperRepository.get_by_arxiv_id_family",
            side_effect=[None, stored],
        ),
        patch("src.routers.paper.make_metadata_fetcher", return_value=fetcher),
        patch(
            "src.routers.paper.HybridIndexingService.index_paper",
            new=AsyncMock(return_value={"chunks_indexed": 3, "chunks_created": 3}),
        ),
        patch(
            "src.routers.paper.MetadataIndexingService.index_paper",
            return_value=True,
        ),
        patch(
            "src.routers.paper.PaperInsightRepository.get_summaries_by_arxiv_ids",
            return_value={},
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/papers/ingest/2401.12345")

    assert response.status_code == 200
    assert response.json()["status"] == "ingested"
    assert response.json()["arxiv_id"] == "2401.12345"
    fetcher.fetch_and_process_papers.assert_awaited_once()

@pytest.mark.asyncio
async def test_base_detail_uses_versioned_catalog_row():
    stored = paper("2401.15884v2")
    with (patch("src.routers.paper.PaperRepository.get_by_arxiv_id", return_value=None),
          patch("src.routers.paper.PaperRepository.get_by_arxiv_id_family", return_value=stored),
          patch("src.routers.paper.vote_states", return_value={stored.arxiv_id: {}})):
        async with AsyncClient(transport=ASGITransport(app=app_with_overrides()), base_url="http://test") as client:
            response = await client.get("/api/v1/papers/2401.15884")
    assert response.json()["arxiv_id"] == stored.arxiv_id
