from functools import lru_cache

from src.config import get_settings

from .parser import PDFParserService


@lru_cache(maxsize=1)
def make_pdf_parser_service() -> PDFParserService:
    """
    Factory function to create a PDF parser service using Docling.
    Uses @lru_cache for automatic memoization to avoid reloading PyTorch models.

    Configuration is loaded from centralized settings (src/config.py).

    Returns:
        PDFParserService: A cached instance of the PDF parser service.
    """
    # Get settings from centralized config
    settings = get_settings()

    # Create PDF parser with settings
    return PDFParserService(
        max_pages=settings.DOCLING_MAX_PAGES if settings.DOCLING_USE_REMOTE else settings.pdf_parser.max_pages,
        use_remote=settings.DOCLING_USE_REMOTE,
        service_url=settings.DOCLING_SERVICE_URL,
        api_key=settings.DOCLING_API_KEY,
        timeout_seconds=settings.DOCLING_TIMEOUT_SECONDS,
        max_file_size_mb=settings.pdf_parser.max_file_size_mb,
        do_ocr=settings.pdf_parser.do_ocr,
        do_tables_structure=settings.pdf_parser.do_tables_structure,
        prefer_tex_source=settings.arxiv.prefer_tex_source,
        fallback_to_pdf=settings.pdf_parser.fallback_to_pdf,
    )


# def reset_pdf_parser() -> None:
#     """
#     Reset the cached instance using lru_cache's built-in cache management.
#     Useful for testing or when configuration changes.
#     """
#     make_pdf_parser_service.cache_clear()
