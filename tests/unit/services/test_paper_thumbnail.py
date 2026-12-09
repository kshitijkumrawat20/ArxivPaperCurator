import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from PIL import Image

from src.services.paper_thumbnail import get_thumbnail, render_first_page, thumbnail_path

SAMPLE = Path(__file__).resolve().parents[3] / "data/arxiv_pdfs/1706.03762v7.pdf"


class ThumbnailTests(unittest.TestCase):
    def test_rejects_paths_and_urls(self):
        for value in ("../secret", "https://example.com/file", "1706.03762/../../x", "1706.03762v0", "1706.03762\n"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                thumbnail_path(Path("cache"), value)

    def test_versions_and_legacy_ids_have_distinct_safe_paths(self):
        root = Path("cache")
        self.assertNotEqual(thumbnail_path(root, "1706.03762v1"), thumbnail_path(root, "1706.03762v7"))
        self.assertEqual(thumbnail_path(root, "hep-th/9901001").parent, root / "thumbnails")

    def test_renders_real_pdf_and_bounds_image(self):
        with tempfile.TemporaryDirectory() as directory:
            output = render_first_page(SAMPLE, Path(directory) / "preview.png")
            with Image.open(output) as image:
                self.assertLessEqual(image.width, 480)
                self.assertLessEqual(image.height, 680)
                self.assertGreater(image.height, image.width)
                low, high = image.convert("L").getextrema()
                self.assertLess(low, high)  # Real page content, not a blank placeholder.

    def test_invalid_pdf_does_not_leave_cached_image(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "bad.pdf"
            source.write_bytes(b"invalid pdf")
            output = Path(directory) / "preview.png"
            with self.assertRaises(Exception):
                render_first_page(source, output)
            self.assertFalse(output.exists())


class ThumbnailCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_requests_download_once_and_use_cached_png(self):
        with tempfile.TemporaryDirectory() as directory:
            client = SimpleNamespace(pdf_cache_dir=directory, download_paper_pdf=AsyncMock(return_value=SAMPLE))
            first, second = await asyncio.gather(get_thumbnail("1706.03762v7", client), get_thumbnail("1706.03762v7", client))
            self.assertEqual(first, second)
            self.assertTrue(first.is_file())
            await get_thumbnail("1706.03762v7", client)
            client.download_paper_pdf.assert_awaited_once()
