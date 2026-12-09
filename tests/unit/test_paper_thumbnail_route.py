import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.dependencies import get_arxiv_client, get_db_session
from src.routers.paper import router


class ThumbnailRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_thumbnail_response_validation_and_failures(self):
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.state.settings = SimpleNamespace(rate_limit=SimpleNamespace(enabled=False))
        app.dependency_overrides[get_db_session] = lambda: object()
        app.dependency_overrides[get_arxiv_client] = lambda: object()
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "preview.png"
            image.write_bytes(b"\x89PNG\r\n\x1a\n")
            with patch("src.routers.paper.PaperRepository.get_by_arxiv_id", return_value=object()) as lookup, patch("src.routers.paper.get_thumbnail", new_callable=AsyncMock, return_value=image) as render:
                async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
                    url = "/api/v1/papers/thumbnail"
                    response = await client.get(url, params={"arxiv_id": "1706.03762v7"})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["content-type"], "image/png")
                    self.assertIn("max-age=86400", response.headers["cache-control"])
                    response = await client.get(url, params={"arxiv_id": "../secret"})
                    self.assertEqual(response.status_code, 422)
                    render.assert_awaited_once()
                    lookup.return_value = None
                    response = await client.get(url, params={"arxiv_id": "1706.03762v7"})
                    self.assertEqual(response.status_code, 404)
                    lookup.return_value = object()
                    render.side_effect = ValueError("private error detail")
                    response = await client.get(url, params={"arxiv_id": "1706.03762v7"})
                    self.assertEqual(response.status_code, 503)
                    self.assertNotIn("private error detail", response.text)
