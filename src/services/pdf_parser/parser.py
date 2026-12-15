import logging
import shutil
from pathlib import Path
from time import perf_counter
from typing import Optional

from src.exception import PDFDownloadException, PDFParsingException, PDFValidationError
from src.schema.pdf_parser.models import PdfContent
from src.services.arxiv.client import ArxivClient

from .docling import DoclingParser

logger = logging.getLogger(__name__)


class PDFParserService:
    """Docling-backed paper parser with TeX-first and PDF fallback support."""

    def __init__(
        self,
        max_pages: int = 80,
        max_file_size_mb: int = 50,
        do_ocr: bool = False,
        do_tables_structure: bool = True,
        prefer_tex_source: bool = True,
        fallback_to_pdf: bool = True,
        use_remote: bool = True,
        service_url: str = "https://kshitijk20-reddit-hack.hf.space",
        api_key: str = "",
        timeout_seconds: float = 90.0,
    ):
        """
        Initialize PDF parser service with configurable limits.

        :param max_pages: Maximum number of pages to process
        :param max_file_size_mb: Maximum file size in MB
        :param do_ocr: Enable OCR for scanned PDFs (default: False, very slow)
        :param do_tables_structure: Extract table structures (default: True)
        """
        self.docling_parser = DoclingParser(
            max_pages=max_pages, max_file_size_mb=max_file_size_mb, do_ocr=do_ocr, do_tables_structure=do_tables_structure,
            use_remote=use_remote, service_url=service_url, api_key=api_key, timeout_seconds=timeout_seconds,
        )
        self.prefer_tex_source = prefer_tex_source
        self.fallback_to_pdf = fallback_to_pdf

    async def parse_pdf(self, pdf_path: Path | None = None, *, pdf_url: str | None = None) -> Optional[PdfContent]:
        """
        Parse PDF using Docling parser only.

        :param pdf_path: Path to PDF file
        :returns: PdfContent object or None if parsing failed
        """
        if self.docling_parser.use_remote and pdf_url:
            return await self.docling_parser.parse_pdf(pdf_path, pdf_url=pdf_url)
        if pdf_path is None or not pdf_path.exists():
            logger.error(f"PDF file not found: {pdf_path}")
            raise PDFValidationError(f"PDF file not found: {pdf_path}")

        try:
            result = await self.docling_parser.parse_pdf(pdf_path)
            if result:
                logger.info(f"Parsed {pdf_path.name}")
                return result
            else:
                logger.error(f"Docling parsing returned no result for {pdf_path.name}")
                raise PDFParsingException(f"Docling parsing returned no result for {pdf_path.name}")

        except (PDFValidationError, PDFParsingException):
            raise
        except Exception as e:
            logger.error(f"Docling parsing error for {pdf_path.name}: {e}")
            raise PDFParsingException(f"Docling parsing error for {pdf_path.name}: {e}")

    async def parse_tex(self, tex_path: Path) -> Optional[PdfContent]:
        """Parse a TeX root file using the native Docling LaTeX backend."""
        if not tex_path.is_file():
            raise PDFValidationError(f"TeX source file not found: {tex_path}")
        try:
            result = await self.docling_parser.parse_tex(tex_path)
            if not result or len(result.raw_text.strip()) < 500:
                extracted_chars = len(result.raw_text.strip()) if result else 0
                raise PDFParsingException(
                    f"Docling extracted insufficient text from TeX source ({extracted_chars} characters)"
                )
            return result
        except (PDFValidationError, PDFParsingException):
            raise
        except Exception as exc:
            logger.exception("TeX parsing error for %s", tex_path)
            raise PDFParsingException(f"TeX parsing error for {tex_path.name}: {exc}") from exc

    async def parse_paper(
        self,
        arxiv_id: str,
        arxiv_client: ArxivClient,
        *,
        max_file_size_bytes: int | None = None,
        pdf_url: str | None = None,
    ) -> PdfContent:
        """Prefer TeX source and fall back to the exact paper PDF when needed."""
        if self.docling_parser.use_remote:
            return await self.parse_pdf(pdf_url=pdf_url or f"https://arxiv.org/pdf/{arxiv_id}.pdf")
        source_dir: Path | None = None
        tex_failure: Exception | None = None

        if self.prefer_tex_source:
            started_at = perf_counter()
            try:
                source_result = await arxiv_client.download_source(arxiv_id)
                source_dir = source_result.source_dir
                if source_result.source_type == "tex" and source_result.root_tex_file:
                    parsed = await self.parse_tex(source_result.root_tex_file)
                    if not parsed or len(parsed.raw_text.strip()) < 500:
                        raise PDFParsingException("TeX source produced insufficient extracted text")
                    parsed.metadata["source_format"] = "tex"
                    parsed.metadata["pdf_fallback"] = False
                    logger.info(
                        "Parsed arXiv paper %s from TeX in %.2fs (%s characters)",
                        arxiv_id,
                        perf_counter() - started_at,
                        len(parsed.raw_text),
                    )
                    return parsed
                tex_failure = PDFParsingException(
                    "arXiv submission is PDF-only"
                    if source_result.source_type == "pdf_only"
                    else "No valid root TeX file was found"
                )
            except Exception as exc:
                tex_failure = exc
                logger.warning(
                    "TeX-first parsing unavailable for %s after %.2fs: %s",
                    arxiv_id,
                    perf_counter() - started_at,
                    exc,
                )
            finally:
                if source_dir is not None:
                    shutil.rmtree(source_dir, ignore_errors=True)

            if not self.fallback_to_pdf:
                if tex_failure is not None:
                    raise PDFParsingException(
                        f"TeX parsing failed for {arxiv_id} and PDF fallback is disabled: {tex_failure}"
                    ) from tex_failure
                raise PDFParsingException(f"TeX parsing failed for {arxiv_id}")

        pdf_path = await arxiv_client.download_paper_pdf(
            arxiv_id,
            max_file_size_bytes=max_file_size_bytes,
        )
        if not pdf_path:
            raise PDFDownloadException(f"PDF download failed for {arxiv_id}")
        pdf_content = await self.parse_pdf(pdf_path)
        if not pdf_content or not (pdf_content.raw_text or "").strip():
            raise PDFParsingException(f"PDF parsing returned no extracted text for {arxiv_id}")
        pdf_content.metadata["source_format"] = "pdf"
        pdf_content.metadata["pdf_fallback"] = bool(self.prefer_tex_source)
        if tex_failure is not None:
            pdf_content.metadata["tex_fallback_reason"] = str(tex_failure)[:500]
        logger.info(
            "Parsed arXiv paper %s from PDF%s",
            arxiv_id,
            " after TeX fallback" if self.prefer_tex_source else "",
        )
        return pdf_content
