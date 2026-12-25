"""Small, cached first-page previews; independent of parsing and LLM preparation."""

import asyncio
import math
import re
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

import pypdfium2 as pdfium

ARXIV_ID_PATTERN = r"(?:\d{4}\.\d{4,5}|[a-zA-Z][a-zA-Z.-]*/\d{7})(?:v[1-9]\d*)?"
MAX_PDF_BYTES = 25 * 1024 * 1024
_render_lock = Lock()  # PDFium is not thread-safe, even across documents.
_preview_slots = asyncio.Semaphore(1)


def thumbnail_path(cache_dir: Path, arxiv_id: str) -> Path:
    if not re.fullmatch(ARXIV_ID_PATTERN, arxiv_id):
        raise ValueError("Invalid arXiv ID")
    return cache_dir / "thumbnails" / (arxiv_id.replace("/", "_") + "-v2.png")


def render_first_page(pdf_path: Path, destination: Path) -> Path:
    if not pdf_path.is_file() or not 0 < pdf_path.stat().st_size <= MAX_PDF_BYTES:
        raise ValueError("PDF unavailable or too large for a preview")
    with _render_lock, pdfium.PdfDocument(str(pdf_path)) as document:
        with closing(document[0]) as page:
            width, height = page.get_size()
            if not all(math.isfinite(n) and n > 0 for n in (width, height)):
                raise ValueError("Invalid PDF page dimensions")
            # Bound both dimensions, including unusually shaped pages.
            with closing(page.render(scale=min(480 / width, 680 / height))) as bitmap:
                image = bitmap.to_pil()
                destination.parent.mkdir(parents=True, exist_ok=True)
                temporary = None
                try:
                    if image.convert("L").getextrema()[0] >= 248:
                        raise ValueError("PDF first page is blank")
                    with NamedTemporaryFile(dir=destination.parent, suffix=".png", delete=False) as output:
                        temporary = Path(output.name)
                        image.save(output, format="PNG")
                    temporary.replace(destination)
                finally:
                    image.close()
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)
    return destination


async def get_thumbnail(arxiv_id: str, arxiv_client) -> Path:
    destination = thumbnail_path(Path(arxiv_client.pdf_cache_dir), arxiv_id)
    if destination.is_file():
        return destination
    async with _preview_slots:
        if destination.is_file():
            return destination
        pdf_path = await arxiv_client.download_paper_pdf(arxiv_id, max_file_size_bytes=MAX_PDF_BYTES)
        if pdf_path is None:
            raise ValueError("PDF unavailable")
        return await asyncio.to_thread(render_first_page, pdf_path, destination)
