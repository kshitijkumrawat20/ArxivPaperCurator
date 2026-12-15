import asyncio
import httpx
import logging
from pathlib import Path
from typing import Optional

import pypdfium2 as pdfium
from src.exception import PDFParsingException, PDFValidationError
from src.schema.pdf_parser.models import PaperFigure, PaperTable, PaperSection, ParserType, PdfContent

logger = logging.getLogger(__name__)

class DoclingParser:
    """Docling PDF parser for scientific papers, optimized for arXiv PDFs. """

    def __init__(
            self,
            max_pages: int = 80,
            max_file_size_mb: int = 50,
            do_ocr: bool = False,
            do_tables_structure: bool = True,
            use_remote: bool = True,
            service_url: str = "https://kshitijk20-reddit-hack.hf.space",
            api_key: str = "",
            timeout_seconds: float = 90.0
    ):
        """
        Initialize DocumentConverter with optimized pipeline options.

        :param max_pages: Maximum number of pages to process
        :param max_file_size_mb: Maximum file size in MB
        :param do_ocr: Enable OCR for scanned PDFs (default: False, very slow)
        :param do_table_structure: Extract table structures (default: True)
        """

        self.use_remote = use_remote
        self.service_url = service_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self._converter = None
        self._latex_converter = None
        if use_remote and not self.service_url:
            raise ValueError("DOCLING_SERVICE_URL is required in remote mode")
        if not use_remote:
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import PdfPipelineOptions
            from docling.document_converter import DocumentConverter, LatexFormatOption, PdfFormatOption
            # configure pipleline options
            pipeline_options = PdfPipelineOptions(
                do_table_structure = do_tables_structure,
                do_ocr = do_ocr,
            )

            self._converter = DocumentConverter(
                format_options = {
                    InputFormat.PDF: PdfFormatOption(
                        pipeline_options=pipeline_options
                    )
                }
            )
            self._latex_converter = DocumentConverter(
                format_options={InputFormat.LATEX: LatexFormatOption()}
            )
        self._warmed_up = False
        self.max_pages = max_pages
        self.max_file_size_mb = max_file_size_mb * 1024 * 1024  # Convert MB to bytes
        self.max_file_size_bytes = self.max_file_size_mb

    def _warm_up_models(self):
        """Pre-warm the models with a small dummy document to avoid cold start."""
        if not self._warmed_up:
            # This happens only once per DoclingParser instance
            self._warmed_up = True

    def _validate_pdf(self, pdf_path: Path):
        """
        Comprehensive PDF validation including size and page limits.

        :param pdf_path: Path to PDF file
        :returns: True if PDF appears valid and within limits, False otherwise
        """
        try:
            # check if file exists and is not empty
            if pdf_path.stat().st_size == 0:
                logger.error(f"PDF file {pdf_path} is empty.")
                raise PDFValidationError("PDF file is empty.")

            with pdf_path.open("rb") as pdf_file:
                if pdf_file.read(5) != b"%PDF-":
                    raise PDFValidationError("File does not have PDF header")

            # check file size limit
            file_size = pdf_path.stat().st_size
            if file_size > self.max_file_size_mb:
                logger.warning(
                    f"PDF file {pdf_path} exceeds the maximum allowed size of {self.max_file_size_mb / (1024 * 1024)} MB, skipping proecessing"
                )
                raise PDFValidationError(f"PDF file exceeds the maximum allowed size of {self.max_file_size_mb / (1024 * 1024)} MB.")

            # check page limit
            pdf_doc = pdfium.PdfDocument(str(pdf_path))
            actual_pages = len(pdf_doc)
            pdf_doc.close()

            if actual_pages > self.max_pages:
                logger.warning(
                    f"PDF file {pdf_path} has {actual_pages} pages, which exceeds the maximum allowed limit of {self.max_pages} pages. Skipping processing."
                )
            return True
        except PDFValidationError:
            raise
        except Exception as e:
            logger.error(f"Error validating PDF file {pdf_path}: {e}")
            raise PDFValidationError(f"Error validating PDF file: {e}")

    async def parse_pdf(self, pdf_path: Path | None = None, *, pdf_url: str | None = None) -> Optional[PdfContent]:
        """
        Parse PDF using Docling parser.
        Uses the hosted service by default.

        :param pdf_path: Path to PDF file
        :returns: PdfContent object or None if parsing failed
        """

        if self.use_remote:
            return await self._parse_remote(pdf_path, pdf_url)
        if pdf_path is None:
            raise PDFValidationError("Local parsing requires a PDF path")

        try:
            # Validate PDF first (inlcudes size and pages  limit s)
            self._validate_pdf(pdf_path)

            # warm up the model on first use
            self._warm_up_models()

            # convert PDF
            # limit processing to avoid memory issue with Large papers
            result = self._converter.convert(
                str(pdf_path),
                max_num_pages=self.max_pages,
                max_file_size=self.max_file_size_bytes,
            )

            return self._to_pdf_content(result.document, source_format="pdf")

        except PDFValidationError as e:
            # Handle size/page limit validation errors gracefully by returning None
            error_msg = str(e).lower()
            if "too large" in error_msg or "too many pages" in error_msg:
                logger.info(f"Skipping PDF processing due to size/page limits: {e}")
                return None
            else:
                # Re-raise other validation errors (corrupted files, etc.)
                raise
        except Exception as e:
            logger.error(f"Failed to parse PDF with Docling: {e}")
            logger.error(f"PDF path: {pdf_path}")
            logger.error(f"PDF size: {pdf_path.stat().st_size} bytes")
            logger.error(f"Error type: {type(e).__name__}")

            # Add specific handling for common issues
            error_msg = str(e).lower()

            # Note: Page and size limit checks are now handled in _validate_pdf method

            if "not valid" in error_msg:
                logger.error("PDF appears to be corrupted or not a valid PDF file")
                raise PDFParsingException(f"PDF appears to be corrupted or invalid: {pdf_path}")
            elif "timeout" in error_msg:
                logger.error("PDF processing timed out - file may be too complex")
                raise PDFParsingException(f"PDF processing timed out: {pdf_path}")
            elif "memory" in error_msg or "ram" in error_msg:
                logger.error("Out of memory - PDF may be too large or complex")
                raise PDFParsingException(f"Out of memory processing PDF: {pdf_path}")
            elif "max_num_pages" in error_msg or "page" in error_msg:
                logger.error(f"PDF processing issue likely related to page limits (current limit: {self.max_pages} pages)")
                raise PDFParsingException(
                    f"PDF processing failed, possibly due to page limit ({self.max_pages} pages). Error: {e}"
                )
            else:
                raise PDFParsingException(f"Failed to parse PDF with Docling: {e}")

    async def _parse_remote(self, pdf_path, pdf_url) -> PdfContent:
        if not pdf_url and (pdf_path is None or not pdf_path.is_file()):
            raise PDFValidationError(f"PDF file not found: {pdf_path}")
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                for attempt in range(3):
                    try:
                        if pdf_url:
                            response = await client.post(
                                f"{self.service_url}/parse-url",
                                json={"pdf_url": pdf_url, "max_pages": self.max_pages},
                                headers={"X-API-Key": self.api_key},
                            )
                        else:
                            with pdf_path.open("rb") as stream:
                                response = await client.post(
                                    f"{self.service_url}/parse-file",
                                    params={"max_pages": self.max_pages},
                                    files={"file": (pdf_path.name, stream, "application/pdf")},
                                    headers={"X-API-Key": self.api_key},
                                )
                        response.raise_for_status()
                        data = response.json()
                        return PdfContent(
                            raw_text=data["raw_text"],
                            sections=data.get("sections", []),
                            metadata=data.get("metadata", {}),
                            parser_used=ParserType.DOCLING,
                        )
                    except (httpx.TimeoutException, httpx.HTTPStatusError) as exc:
                        retryable = isinstance(exc, httpx.TimeoutException) or exc.response.status_code in {502, 503, 504}
                        if not retryable or attempt == 2:
                            raise
                        await asyncio.sleep(3)
        except Exception as exc:
            raise PDFParsingException(f"Hosted Docling parsing failed: {exc}") from exc

    async def parse_tex(self, tex_path: Path) -> Optional[PdfContent]:
        """Parse TeX directly through Docling's native LaTeX backend."""
        if self.use_remote:
            raise PDFParsingException("TeX parsing requires DOCLING_USE_REMOTE=false")
        try:
            if not tex_path.is_file():
                raise PDFValidationError(f"TeX source file not found: {tex_path}")
            result = self._latex_converter.convert(str(tex_path))
            parsed = self._to_pdf_content(result.document, source_format="tex")
            if len(parsed.raw_text.strip()) < 500:
                raise PDFParsingException(
                    f"Docling extracted insufficient text from TeX source ({len(parsed.raw_text.strip())} characters)"
                )
            return parsed
        except (PDFValidationError, PDFParsingException):
            raise
        except Exception as exc:
            logger.exception("Failed to parse TeX source with Docling: %s", tex_path)
            raise PDFParsingException(f"Failed to parse TeX source with Docling: {exc}") from exc

    @staticmethod
    def _to_pdf_content(doc, *, source_format: str) -> PdfContent:
        sections = []
        current_section = {"title": "Content", "content": "", "level": 1}
        for element in doc.texts:
            if hasattr(element, "label") and element.label in ["title", "section_header"]:
                if current_section["content"].strip():
                    sections.append(
                        PaperSection(
                            title=current_section["title"],
                            content=current_section["content"].strip(),
                            level=current_section["level"],
                        )
                    )
                current_section = {"title": element.text.strip(), "content": "", "level": 1}
            elif hasattr(element, "text") and element.text:
                current_section["content"] += element.text + "\n"

        if current_section["content"].strip():
            sections.append(
                PaperSection(
                    title=current_section["title"],
                    content=current_section["content"].strip(),
                    level=current_section["level"],
                )
            )

        if source_format == "tex":
            raw_text = doc.export_to_markdown()
        else:
            raw_text = doc.export_to_text()
        return PdfContent(
            sections=sections,
            figures=[],
            tables=[],
            raw_text=raw_text,
            references=[],
            parser_used=ParserType.DOCLING,
            metadata={
                "source": "docling",
                "note": (
                    "Content extracted from PDF, metadata comes from arXiv API"
                    if source_format == "pdf"
                    else "Content extracted from TeX source, metadata comes from arXiv API"
                ),
                "source_format": source_format,
            },
        )

