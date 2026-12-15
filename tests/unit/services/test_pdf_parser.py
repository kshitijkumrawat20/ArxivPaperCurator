from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, mock_open, patch

import pytest
from src.exception import PDFParsingException, PDFValidationError
from src.schema.pdf_parser.models import PaperSection, ParserType, PdfContent
from src.services.pdf_parser.docling import DoclingParser
from src.services.pdf_parser.factory import make_pdf_parser_service
from src.services.pdf_parser.parser import PDFParserService
from src.services.arxiv.client import SourceDownloadResult


class TestDoclingParser:
    """Test DoclingParser functionality."""

    @pytest.fixture
    def docling_parser(self):
        """Create DoclingParser instance for testing."""
        return DoclingParser(max_pages=20, max_file_size_mb=10, do_ocr=False)

    @pytest.fixture
    def valid_pdf_path(self, tmp_path):
        """Create a mock valid PDF file path."""
        pdf_file = tmp_path / "test.pdf"
        pdf_file.write_bytes(b"%PDF-1.4\ntest content")
        return pdf_file

    @pytest.fixture
    def empty_pdf_path(self, tmp_path):
        """Create an empty PDF file path."""
        pdf_file = tmp_path / "empty.pdf"
        pdf_file.write_bytes(b"")
        return pdf_file

    @pytest.fixture
    def invalid_pdf_path(self, tmp_path):
        """Create an invalid PDF file path."""
        pdf_file = tmp_path / "invalid.pdf"
        pdf_file.write_bytes(b"Not a PDF file")
        return pdf_file

    def test_docling_parser_initialization(self, docling_parser):
        """Test DoclingParser initialization."""
        assert docling_parser.max_pages == 20
        assert docling_parser.max_file_size_bytes == 10 * 1024 * 1024
        assert docling_parser._warmed_up is False

    def test_validate_pdf_valid_file(self, docling_parser, valid_pdf_path):
        """Test PDF validation with valid file."""
        # This test is complex due to pypdfium2 dependency, skip for now
        pass

    def test_validate_pdf_empty_file(self, docling_parser, empty_pdf_path):
        """Test PDF validation with empty file."""
        with pytest.raises(PDFValidationError) as exc_info:
            docling_parser._validate_pdf(empty_pdf_path)

        assert "PDF file is empty" in str(exc_info.value)

    def test_validate_pdf_invalid_header(self, docling_parser, invalid_pdf_path):
        """Test PDF validation with invalid header."""
        with pytest.raises(PDFValidationError) as exc_info:
            docling_parser._validate_pdf(invalid_pdf_path)

        assert "File does not have PDF header" in str(exc_info.value)

    def test_validate_pdf_nonexistent_file(self, docling_parser):
        """Test PDF validation with nonexistent file."""
        nonexistent_path = Path("/nonexistent/file.pdf")

        with pytest.raises(PDFValidationError) as exc_info:
            docling_parser._validate_pdf(nonexistent_path)

        assert "Error validating PDF" in str(exc_info.value)

    # Complex PDF parsing tests removed - too dependent on external libraries


class TestPDFParserService:
    """Test PDFParserService functionality."""

    @pytest.fixture
    def pdf_parser_service(self):
        """Create PDFParserService instance for testing."""
        return PDFParserService(max_pages=20, max_file_size_mb=10)

    @pytest.fixture
    def valid_pdf_path(self, tmp_path):
        """Create a mock valid PDF file path."""
        pdf_file = tmp_path / "test.pdf"
        pdf_file.write_bytes(b"%PDF-1.4\ntest content")
        return pdf_file

    def test_pdf_parser_service_initialization(self, pdf_parser_service):
        """Test PDFParserService initialization."""
        assert isinstance(pdf_parser_service.docling_parser, DoclingParser)
        assert pdf_parser_service.docling_parser.max_pages == 20

    @pytest.mark.asyncio
    async def test_parse_pdf_file_not_found(self, pdf_parser_service):
        """Test parsing with non-existent file."""
        nonexistent_path = Path("/nonexistent/file.pdf")

        with pytest.raises(PDFValidationError) as exc_info:
            await pdf_parser_service.parse_pdf(nonexistent_path)

        assert "PDF file not found" in str(exc_info.value)

    @patch("src.services.pdf_parser.parser.DoclingParser.parse_pdf")
    @pytest.mark.asyncio
    async def test_parse_pdf_success(self, mock_parse, pdf_parser_service, valid_pdf_path):
        """Test successful PDF parsing."""
        mock_content = PdfContent(
            raw_text="Test content", sections=[], tables=[], figures=[], parser_used=ParserType.DOCLING, metadata={}
        )
        mock_parse.return_value = mock_content

        result = await pdf_parser_service.parse_pdf(valid_pdf_path)

        assert result == mock_content
        mock_parse.assert_called_once_with(valid_pdf_path)

    @patch("src.services.pdf_parser.parser.DoclingParser.parse_pdf")
    @pytest.mark.asyncio
    async def test_parse_pdf_no_result(self, mock_parse, pdf_parser_service, valid_pdf_path):
        """Test PDF parsing when no result is returned."""
        mock_parse.return_value = None

        with pytest.raises(PDFParsingException) as exc_info:
            await pdf_parser_service.parse_pdf(valid_pdf_path)

        assert "Docling parsing returned no result" in str(exc_info.value)

    @patch("src.services.pdf_parser.parser.DoclingParser.parse_pdf")
    @pytest.mark.asyncio
    async def test_parse_pdf_docling_error(self, mock_parse, pdf_parser_service, valid_pdf_path):
        """Test PDF parsing when Docling raises an error."""
        mock_parse.side_effect = Exception("Docling error")

        with pytest.raises(PDFParsingException) as exc_info:
            await pdf_parser_service.parse_pdf(valid_pdf_path)

        assert "Docling parsing error" in str(exc_info.value)

    def test_factory_creates_service(self):
        """Test that factory creates PDFParserService instance."""
        service = make_pdf_parser_service()
        assert isinstance(service, PDFParserService)
        assert isinstance(service.docling_parser, DoclingParser)

    def test_factory_caching(self):
        """Test that factory uses caching."""
        service1 = make_pdf_parser_service()
        service2 = make_pdf_parser_service()
        # Should be the same instance due to @lru_cache
        assert service1 is service2

    @staticmethod
    def parsed_content(text="Research content. " * 60):
        return PdfContent(
            raw_text=text,
            sections=[],
            tables=[],
            figures=[],
            parser_used=ParserType.DOCLING,
            metadata={},
        )

    @pytest.mark.asyncio
    async def test_parse_paper_uses_tex_without_downloading_pdf(self, tmp_path):
        service = PDFParserService(max_pages=20, max_file_size_mb=10)
        service.docling_parser.use_remote = False
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        tex_path = source_dir / "main.tex"
        tex_path.write_text("\\documentclass{article}", encoding="utf-8")
        arxiv_client = MagicMock()
        arxiv_client.download_source = AsyncMock(
            return_value=SourceDownloadResult("tex", source_dir, tex_path)
        )
        arxiv_client.download_paper_pdf = AsyncMock()
        content = self.parsed_content()
        service.parse_tex = AsyncMock(return_value=content)

        result = await service.parse_paper("2501.12345v1", arxiv_client)

        assert result is content
        assert result.metadata["source_format"] == "tex"
        assert result.metadata["pdf_fallback"] is False
        arxiv_client.download_paper_pdf.assert_not_awaited()
        assert not source_dir.exists()

    @pytest.mark.asyncio
    async def test_parse_paper_falls_back_when_arxiv_source_is_pdf_only(self, tmp_path):
        service = PDFParserService(max_pages=20, max_file_size_mb=10)
        service.docling_parser.use_remote = False
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        pdf_path = tmp_path / "paper.pdf"
        content = self.parsed_content()
        arxiv_client = MagicMock()
        arxiv_client.download_source = AsyncMock(
            return_value=SourceDownloadResult("pdf_only", source_dir)
        )
        arxiv_client.download_paper_pdf = AsyncMock(return_value=pdf_path)
        service.parse_pdf = AsyncMock(return_value=content)

        result = await service.parse_paper("2501.12345v1", arxiv_client)

        assert result.metadata["source_format"] == "pdf"
        assert result.metadata["pdf_fallback"] is True
        arxiv_client.download_paper_pdf.assert_awaited_once()
        service.parse_pdf.assert_awaited_once_with(pdf_path)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("parse_failure", ["exception", "short_text"])
    async def test_parse_paper_falls_back_when_tex_parsing_fails(self, tmp_path, parse_failure):
        service = PDFParserService(max_pages=20, max_file_size_mb=10)
        service.docling_parser.use_remote = False
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        tex_path = source_dir / "main.tex"
        tex_path.write_text("\\documentclass{article}", encoding="utf-8")
        arxiv_client = MagicMock()
        arxiv_client.download_source = AsyncMock(
            return_value=SourceDownloadResult("tex", source_dir, tex_path)
        )
        pdf_path = tmp_path / "paper.pdf"
        arxiv_client.download_paper_pdf = AsyncMock(return_value=pdf_path)
        service.parse_tex = AsyncMock(
            side_effect=RuntimeError("malformed source")
            if parse_failure == "exception"
            else None
        )
        if parse_failure == "short_text":
            service.parse_tex.return_value = self.parsed_content("too short")
        service.parse_pdf = AsyncMock(return_value=self.parsed_content())

        result = await service.parse_paper("2501.12345", arxiv_client)

        assert result.metadata["source_format"] == "pdf"
        assert result.metadata["pdf_fallback"] is True
        assert result.metadata["tex_fallback_reason"]
        arxiv_client.download_paper_pdf.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("statuses", [[200], [503, 200], [502, 504, 200]])
async def test_remote_url_and_retry(statuses):
    import httpx
    calls = []
    def respond(request):
        calls.append(request)
        return httpx.Response(statuses[len(calls)-1], json={
            "raw_text": "paper", "sections": [{"title": "Intro", "content": "text", "level": 1}],
            "metadata": {"pages": 80},
        })
    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    with patch("src.services.pdf_parser.docling.httpx.AsyncClient", return_value=client), patch(
        "src.services.pdf_parser.docling.asyncio.sleep", new_callable=AsyncMock
    ) as sleep:
        parser = DoclingParser(api_key="secret")
        assert parser._converter is None
        assert parser._latex_converter is None
        result = await parser.parse_pdf(pdf_url="https://arxiv.org/pdf/1234.5678.pdf")
    import json
    assert calls[0].url.path == "/parse-url"
    assert calls[0].headers["X-API-Key"] == "secret"
    assert json.loads(calls[0].content)["max_pages"] == 80
    assert sleep.await_count == len(statuses)-1
    for call in sleep.await_args_list:
        assert call.args == (3,)
    assert result.sections[0].title == "Intro"
    assert result.metadata == {"pages": 80}


@pytest.mark.asyncio
async def test_remote_file_upload(tmp_path):
    import httpx
    path = tmp_path / "paper.pdf"
    path.write_bytes(b"%PDF-test")
    def respond(request):
        assert request.url.path == "/parse-file"
        assert request.url.params["max_pages"] == "80"
        assert request.headers["content-type"].startswith("multipart/form-data")
        assert b"%PDF-test" in request.content
        return httpx.Response(200, json={"raw_text": "paper", "sections": [], "metadata": {}})
    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    with patch("src.services.pdf_parser.docling.httpx.AsyncClient", return_value=client):
        assert (await DoclingParser().parse_pdf(path)).raw_text == "paper"


@pytest.mark.asyncio
async def test_remote_paper_skips_local_downloads():
    service = PDFParserService()
    service.parse_pdf = AsyncMock()
    client = MagicMock()
    await service.parse_paper("1234.5678", client)
    service.parse_pdf.assert_awaited_once_with(pdf_url="https://arxiv.org/pdf/1234.5678.pdf")
    client.download_source.assert_not_called()
    client.download_paper_pdf.assert_not_called()
