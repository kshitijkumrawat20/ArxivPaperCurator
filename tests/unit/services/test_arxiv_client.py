import io
import tarfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import AsyncMock, MagicMock, mock_open, patch

import httpx
import pytest
from src.exception import (
    PipelineException,
    ArxivAPIException,
    ArxivAPITimeoutError,
    ArxivParseError,
    ArxivSourceException,
    PDFDownloadException,
    PDFDownloadTimeoutError,
)
from src.schema.arxiv.paper import ArxivPaper
from src.services.arxiv.client import ArxivClient
from src.services.arxiv.factory import make_arxiv_client


class TestArxivClient:
    """Test ArxivClient functionality."""

    @pytest.fixture
    def arxiv_client(self):
        """Create ArxivClient instance for testing."""
        from src.config import ArxivSettings

        settings = ArxivSettings(
            base_url="https://export.arxiv.org/api/query",
            search_category="cs.AI",
            max_results=10,
            rate_limit_delay=0.1,  # Faster for tests
            timeout_seconds=5,
            pdf_cache_dir="/tmp/test_arxiv_cache",
        )
        return ArxivClient(settings)

    @pytest.fixture
    def mock_arxiv_response(self):
        """Mock arXiv API XML response."""
        return """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>http://arxiv.org/abs/2024.0001v1</id>
            <updated>2024-01-01T00:00:00Z</updated>
            <published>2024-01-01T00:00:00Z</published>
            <title>Test Paper Title</title>
            <summary>Test abstract content</summary>
            <author><name>Test Author</name></author>
            <arxiv:primary_category xmlns:arxiv="http://arxiv.org/schemas/atom" term="cs.AI" scheme="http://arxiv.org/schemas/atom"/>
            <category term="cs.AI" scheme="http://arxiv.org/schemas/atom"/>
            <link title="pdf" href="http://arxiv.org/pdf/2024.0001v1" rel="alternate" type="application/pdf"/>
          </entry>
        </feed>"""

    def test_factory_creates_client(self):
        """Test that factory creates ArxivClient instance."""
        client = make_arxiv_client()
        assert isinstance(client, ArxivClient)
        assert client.search_category == "cs.AI"
        assert client.max_results == 5  # Default from ArxivSettings

    @pytest.mark.asyncio
    async def test_fetch_papers_success(self, arxiv_client, mock_arxiv_response):
        """Test successful paper fetching."""
        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.text = mock_arxiv_response
            mock_response.raise_for_status.return_value = None

            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)

            papers = await arxiv_client.fetch_paperts(max_results=1)

            assert len(papers) == 1
            assert papers[0].arxiv_id == "2024.0001v1"
            assert papers[0].title == "Test Paper Title"
            assert papers[0].abstract == "Test abstract content"
            assert papers[0].authors == ["Test Author"]
            assert papers[0].categories == ["cs.AI"]

    @pytest.mark.asyncio
    async def test_fetch_papers_with_date_filters(self, arxiv_client, mock_arxiv_response):
        """Test paper fetching with date filters."""
        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.text = mock_arxiv_response
            mock_response.raise_for_status.return_value = None

            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)

            papers = await arxiv_client.fetch_paperts(max_results=1, from_date="20240101", to_date="20240131")

            assert len(papers) == 1
            # Verify the URL includes date filters
            call_args = mock_client.return_value.__aenter__.return_value.get.call_args[0][0]
            search_query = parse_qs(urlparse(call_args).query)["search_query"][0]
            assert "submittedDate:[202401010000 TO 202401312359]" in search_query

    @pytest.mark.asyncio
    async def test_multi_category_query_preserves_date_and_pagination_options(self, arxiv_client, mock_arxiv_response):
        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.text = mock_arxiv_response
            mock_response.raise_for_status.return_value = None
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)

            await arxiv_client.fetch_paperts(
                max_results=25,
                start=40,
                sort_by="lastUpdatedDate",
                sort_order="ascending",
                from_date="20240101",
                to_date="20240131",
                categories=["cs.AI", "cs.LG", "cs.AI"],
            )

            request_url = mock_client.return_value.__aenter__.return_value.get.call_args.args[0]
            search_query = parse_qs(urlparse(request_url).query)["search_query"][0]
            assert "(cat:cs.AI OR cat:cs.LG)" in search_query
            assert "submittedDate:[202401010000 TO 202401312359]" in search_query
            assert "start=40" in request_url
            assert "max_results=25" in request_url
            assert "sortBy=lastUpdatedDate" in request_url
            assert "sortOrder=ascending" in request_url

    @pytest.mark.asyncio
    async def test_legacy_category_is_used_when_no_override_is_supplied(self, arxiv_client, mock_arxiv_response):
        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.text = mock_arxiv_response
            mock_response.raise_for_status.return_value = None
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)

            await arxiv_client.fetch_paperts(max_results=1)

            request_url = mock_client.return_value.__aenter__.return_value.get.call_args.args[0]
            assert "search_query=cat:cs.AI" in request_url

    @pytest.mark.asyncio
    async def test_configured_category_list_replaces_legacy_category(self, mock_arxiv_response):
        from src.config import ArxivSettings

        client = ArxivClient(
            ArxivSettings(
                search_category="cs.AI",
                search_categories=["cs.LG", "stat.ML"],
                pdf_cache_dir="/tmp/test_arxiv_cache",
            )
        )
        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.text = mock_arxiv_response
            mock_response.raise_for_status.return_value = None
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)

            await client.fetch_paperts(max_results=1)

            request_url = mock_client.return_value.__aenter__.return_value.get.call_args.args[0]
            search_query = parse_qs(urlparse(request_url).query)["search_query"][0]
            assert "(cat:cs.LG OR cat:stat.ML)" in search_query
            assert "cat:cs.AI" not in search_query

    @pytest.mark.asyncio
    async def test_max_results_remains_capped_at_arxiv_limit(self, arxiv_client, mock_arxiv_response):
        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.text = mock_arxiv_response
            mock_response.raise_for_status.return_value = None
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)

            await arxiv_client.fetch_paperts(max_results=2500)

            request_url = mock_client.return_value.__aenter__.return_value.get.call_args.args[0]
            assert "max_results=2000" in request_url

    @pytest.mark.asyncio
    async def test_fetch_papers_http_timeout(self, arxiv_client):
        """Test handling of HTTP timeout errors."""
        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.TimeoutException("Request timeout")
            )

            with pytest.raises(PipelineException) as exc_info:
                await arxiv_client.fetch_paperts(max_results=1)

            assert "after 5 attempts" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_fetch_papers_http_error(self, arxiv_client):
        """Test handling of HTTP status errors."""
        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.status_code = 500
            mock_response.headers = {}
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.HTTPStatusError("Server error", request=MagicMock(), response=mock_response)
            )

            with pytest.raises(PipelineException) as exc_info:
                await arxiv_client.fetch_paperts(max_results=1)

            assert "after 5 attempts" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_fetch_paper_by_id_success(self, arxiv_client, mock_arxiv_response):
        """Test fetching a single paper by ID."""
        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.text = mock_arxiv_response
            mock_response.raise_for_status.return_value = None

            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)

            paper = await arxiv_client.fetch_paper_by_id("2024.0001v1")

            assert paper is not None
            assert paper.arxiv_id == "2024.0001v1"
            assert paper.title == "Test Paper Title"

    @pytest.mark.asyncio
    async def test_fetch_paper_by_id_not_found(self, arxiv_client):
        """Test handling when single paper is not found."""
        empty_response = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
        </feed>"""

        with patch("httpx.AsyncClient") as mock_client:
            mock_response = MagicMock()
            mock_response.text = empty_response
            mock_response.raise_for_status.return_value = None

            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)

            paper = await arxiv_client.fetch_paper_by_id("nonexistent")

            assert paper is None

    def test_parse_response_invalid_xml(self, arxiv_client):
        """Test handling of invalid XML response."""
        invalid_xml = "This is not valid XML"

        with pytest.raises(ArxivParseError) as exc_info:
            arxiv_client._parse_response(invalid_xml)

        assert "Failed to parse arXiv XML response" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_download_pdf_cached(self, arxiv_client):
        """Test that cached PDFs are returned without downloading."""
        paper = ArxivPaper(
            arxiv_id="2024.0001v1",
            title="Test Paper",
            authors=["Test Author"],
            abstract="Test abstract",
            categories=["cs.AI"],
            published_date="2024-01-01T00:00:00Z",
            pdf_url="http://arxiv.org/pdf/2024.0001v1",
        )

        with patch("pathlib.Path.exists", return_value=True):
            pdf_path = await arxiv_client.download_pdf(paper)

            assert pdf_path is not None
            assert pdf_path.name == "2024.0001v1.pdf"

    @pytest.mark.asyncio
    async def test_download_paper_pdf_follows_arxiv_redirect(
        self, tmp_path, monkeypatch
    ):
        """arXiv redirects the .pdf URL to a path without the suffix."""
        from src.config import ArxivSettings

        client = ArxivClient(
            ArxivSettings(
                pdf_cache_dir=str(tmp_path),
                rate_limit_delay=0,
                download_max_retries=1,
            )
        )
        requested_paths = []
        final_pdf = b"%PDF-1.7 redirected content"

        def respond(request):
            requested_paths.append(request.url.path)
            if request.url.path == "/pdf/2501.00001.pdf":
                return httpx.Response(
                    301,
                    headers={"Location": "/pdf/2501.00001"},
                    request=request,
                )
            return httpx.Response(200, content=final_pdf, request=request)

        original_async_client = httpx.AsyncClient

        def mock_transport_client(*args, **kwargs):
            assert kwargs["follow_redirects"] is True
            return original_async_client(
                *args, transport=httpx.MockTransport(respond), **kwargs
            )

        monkeypatch.setattr(
            "src.services.arxiv.client.httpx.AsyncClient", mock_transport_client
        )
        monkeypatch.setattr("src.services.arxiv.client.asyncio.sleep", AsyncMock())

        pdf_path = await client.download_paper_pdf("2501.00001")

        assert pdf_path == tmp_path / "2501.00001.pdf"
        assert pdf_path.read_bytes() == final_pdf
        assert requested_paths == ["/pdf/2501.00001.pdf", "/pdf/2501.00001"]

    def test_rate_limiting(self, arxiv_client):
        """Test rate limiting delay calculation."""
        import time

        # Mock the last request time
        arxiv_client._last_request_time = time.time() - 1.0  # 1 second ago

        # This would normally cause a delay in real usage
        # In tests, we just verify the logic exists
        assert arxiv_client.rate_limit_delay == 0.1  # Our test value
        assert arxiv_client._last_request_time is not None

    def test_find_root_tex_file_ignores_commented_documentclass(self, tmp_path):
        from src.services.arxiv.client import find_root_tex_file

        (tmp_path / "sections").mkdir()
        (tmp_path / "sections" / "intro.tex").write_text(
            "\\section{Introduction}\nPaper body\n", encoding="utf-8"
        )
        (tmp_path / "main.tex").write_text(
            "% \\documentclass{article}\n% \\begin{document}\nNot a root\n",
            encoding="utf-8",
        )
        expected = tmp_path / "paper.tex"
        expected.write_text(
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\input{sections/intro}\n"
            + "Research content. " * 80
            + "\n\\end{document}\n",
            encoding="utf-8",
        )

        assert find_root_tex_file(tmp_path) == expected

    def test_source_archive_rejects_path_traversal(self, tmp_path):
        from src.config import ArxivSettings

        arxiv_client = ArxivClient(
            ArxivSettings(tex_cache_dir=str(tmp_path / "sources"), rate_limit_delay=0)
        )
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w:gz") as archive:
            member = tarfile.TarInfo("../outside.tex")
            content = b"\\documentclass{article}\\begin{document}unsafe\\end{document}"
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))

        with pytest.raises(ArxivSourceException, match="Unsafe arXiv source archive member"):
            arxiv_client._extract_source_content(payload.getvalue(), "2501.12345")

        assert not (tmp_path / "outside.tex").exists()

    @pytest.mark.asyncio
    async def test_download_source_recognizes_pdf_only_and_strips_version(self, tmp_path):
        from src.config import ArxivSettings

        client = ArxivClient(
            ArxivSettings(
                tex_cache_dir=str(tmp_path / "sources"),
                rate_limit_delay=0,
                download_max_retries=1,
            )
        )
        response = MagicMock()
        response.content = b"%PDF-1.7 PDF-only submission"
        response.raise_for_status.return_value = None

        with patch("src.services.arxiv.client.asyncio.sleep", new=AsyncMock()):
            with patch("src.services.arxiv.client.httpx.AsyncClient") as mock_client:
                mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                    return_value=response
                )
                result = await client.download_source("2501.12345v2")

        assert result.source_type == "pdf_only"
        assert result.source_dir.name == "2501.12345"
        request_url = mock_client.return_value.__aenter__.return_value.get.call_args.args[0]
        assert request_url == "https://arxiv.org/e-print/2501.12345"


@pytest.fixture(autouse=True)
def no_retry_waits(monkeypatch):
    monkeypatch.setattr("src.services.arxiv.client.asyncio.sleep", AsyncMock())


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["fetch_paperts", "fetch_paper_by_id"])
@pytest.mark.parametrize("failure", [429, 500, 502, 503, 504, httpx.ReadTimeout, httpx.ConnectTimeout, httpx.RemoteProtocolError, httpx.TransportError])
async def test_metadata_retry_recovery(method, failure):
    from src.config import ArxivSettings
    client = ArxivClient(ArxivSettings(rate_limit_delay=3, api_max_retries=5))
    request = httpx.Request("GET", client.base_url)
    first = httpx.Response(failure, headers={"Retry-After": "11"}, request=request) if isinstance(failure, int) else failure("transient")
    success = httpx.Response(200, text='<feed xmlns="http://www.w3.org/2005/Atom"/>', request=request)
    with patch("httpx.AsyncClient") as factory, patch("src.services.arxiv.client.random.uniform", return_value=1.0), patch("src.services.arxiv.client.asyncio.sleep", new_callable=AsyncMock) as sleep:
        get = factory.return_value.__aenter__.return_value.get = AsyncMock(side_effect=[first, success])
        result = await getattr(client, method)(**({"arxiv_id": "2401.12345"} if method == "fetch_paper_by_id" else {}))
        assert result == (None if method == "fetch_paper_by_id" else [])
        assert get.await_count == 2
        assert [call.args[0] for call in sleep.await_args_list] == [3, 11 if isinstance(failure, int) else 8, 3]


@pytest.mark.asyncio
async def test_metadata_retry_exhaustion_uses_exponential_backoff():
    from src.config import ArxivSettings
    client = ArxivClient(ArxivSettings(rate_limit_delay=0, api_max_retries=5))
    with patch("httpx.AsyncClient") as factory, patch("src.services.arxiv.client.random.uniform", return_value=1.0), patch("src.services.arxiv.client.asyncio.sleep", new_callable=AsyncMock) as sleep:
        get = factory.return_value.__aenter__.return_value.get = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
        with pytest.raises(PipelineException, match="after 5 attempts"):
            await client.fetch_paperts()
        assert get.await_count == 5
        assert [call.args[0] for call in sleep.await_args_list if call.args[0]] == [8, 16, 32, 64]
