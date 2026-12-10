import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.dependencies import get_db_session, get_opensearch_client
from src.routers.paper import router


class PublicPortalAccessTests(unittest.IsolatedAsyncioTestCase):
    def make_app(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.state.settings = SimpleNamespace(rate_limit=SimpleNamespace(enabled=False))
        app.dependency_overrides[get_db_session] = lambda: object()
        app.dependency_overrides[get_opensearch_client] = lambda: object()
        return app

    async def test_public_catalog_and_leaderboards_without_token(self):
        app = self.make_app()
        with patch("src.routers.paper.MetadataDiscoveryService.search", return_value={"total": 0, "hits": []}), patch("src.routers.paper.PaperInsightRepository.get_summaries_by_arxiv_ids", return_value={}), patch("src.routers.paper.PaperInsightRepository.get_tasks_summary", return_value={"total_groups": 0, "groups": []}):
            async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
                for path in ("/papers/discover", "/papers/tasks/summary"):
                    response = await client.get("/api/v1" + path)
                    self.assertEqual(response.status_code, 200, response.text)

    async def test_anonymous_actions_rejected_before_services_run(self):
        app = self.make_app()
        async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
            for path in ("match-project", "1706.03762v7/ask", "1706.03762v7/prepare", "1706.03762v7/deep-dive", "1706.03762v7/insights/generate"):
                response = await client.post("/api/v1/papers/" + path, json={})
                self.assertEqual(response.status_code, 401, response.text)
                self.assertEqual(response.headers["www-authenticate"], "Bearer")
