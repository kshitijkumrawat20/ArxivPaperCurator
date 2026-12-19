import asyncio
import gzip
import io
import math
import random
from email.utils import parsedate_to_datetime
import logging 
import os
import re
import shutil
import tarfile
import tempfile
import time 
import xml.etree.ElementTree as ET 
from dataclasses import dataclass
from functools import cached_property # what it does is that it caches the result of a property method so that it is only computed once and then stored for future access. This can improve performance if the property is expensive to compute and is accessed multiple times.
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Dict, List, Literal, Optional
from urllib.parse import urlencode, quote 
import httpx 
from src.config import ArxivSettings
from src.exception import PipelineException, ArxivAPIException, ArxivAPIRateLimitError, ArxivAPITimeoutError, ArxivParseError, ArxivSourceException, PDFDownloadTimeoutError, PDFDownloadException
from src.schema.arxiv.paper import ArxivPaper

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SourceDownloadResult:
    source_type: Literal["tex", "pdf_only", "no_root_tex"]
    source_dir: Path
    root_tex_file: Path | None = None


def _strip_tex_comments(line: str) -> str:
    """Remove unescaped TeX comments from one line."""
    return re.split(r"(?<!\\)%", line, maxsplit=1)[0]


def find_root_tex_file(extract_dir: Path) -> Path | None:
    """Find a compilable root TeX file, preferring common names and included sources."""
    if not extract_dir.is_dir():
        return None

    candidates: list[tuple[Path, int, int]] = []
    for tex_path in extract_dir.rglob("*.tex"):
        try:
            content = tex_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            logger.warning("Unable to read possible TeX root file %s", tex_path)
            continue

        uncommented = "\n".join(_strip_tex_comments(line) for line in content.splitlines())
        if not (
            re.search(r"\\documentclass(?:\s*\[[^\]]*\])?\s*\{", uncommented)
            and re.search(r"\\begin\s*\{\s*document\s*\}", uncommented)
        ):
            continue
        include_count = len(re.findall(r"\\(?:input|include)\s*\{", uncommented))
        candidates.append((tex_path, include_count, len(content)))

    if not candidates:
        return None

    preferred_names = {"main.tex": 0, "paper.tex": 1, "ms.tex": 2, "article.tex": 3}
    preferred = [item for item in candidates if item[0].name.lower() in preferred_names]
    if preferred:
        return min(
            preferred,
            key=lambda item: (
                preferred_names[item[0].name.lower()],
                -item[1],
                -item[2],
            ),
        )[0]
    return max(candidates, key=lambda item: (item[1], item[2]))[0]


class ArxivClient:
    """Client for fetching papers from arxiv API."""
    
    def __init__(self, settings: ArxivSettings):
        self._metadata_lock = asyncio.Lock()
        self._settings = settings 
        self._last_request_time : Optional[float] = None  # Track the time of the last request for rate limiting

    @cached_property
    def pdf_cache_dir(self) -> Path: 
        """PDF cache directory"""
        cache_dir = Path(self._settings.pdf_cache_dir)
        cache_dir.mkdir(parents=True, exist_ok = True)
        return cache_dir

    @cached_property
    def tex_cache_dir(self) -> Path:
        """TeX source cache directory."""
        cache_dir = Path(self._settings.tex_cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir

    @property
    def base_url(self) -> str: 
        return self._settings.base_url 

    @property
    def namespaces(self) -> Dict[str, str]:
        return self._settings.namespaces
    
    @property 
    def rate_limit_delay(self) -> float:
        return self._settings.rate_limit_delay
    
    @property 
    def timeout_seconds(self) -> int:
        return self._settings.timeout_seconds
    
    @property
    def max_results(self) -> int:
        return self._settings.max_results

    @property
    def search_category(self) -> str:
        return self._settings.search_category

    @property
    def search_categories(self) -> List[str]:
        """Configured categories, falling back to the legacy single-category setting."""
        categories = self._settings.search_categories or [self.search_category]
        return list(dict.fromkeys(category.strip() for category in categories if category.strip()))

    @property
    def process_pdfs(self) -> bool:
        """Whether scheduled ingestion should download and parse PDFs by default."""
        return self._settings.process_pdfs

    @property
    def prefer_tex_source(self) -> bool:
        return self._settings.prefer_tex_source

    @staticmethod
    def clean_arxiv_id(arxiv_id: str) -> str:
        """Validate an arXiv identifier and remove a trailing version suffix."""
        value = arxiv_id.strip()
        if not value or value != arxiv_id or not re.fullmatch(r"[A-Za-z0-9._/-]+", value):
            raise ValueError("Invalid arXiv ID")
        clean_id = re.sub(r"v\d+$", "", value)
        parts = clean_id.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise ValueError("Invalid arXiv ID path")
        return clean_id

    def _source_cache_path(self, clean_arxiv_id: str) -> Path:
        return self.tex_cache_dir / clean_arxiv_id.replace("/", "_")

    @staticmethod
    def _validate_archive_member(member: tarfile.TarInfo, extract_root: Path) -> Path:
        """Reject unsafe paths and non-regular tar entries before writing any file."""
        name = member.name
        posix_name = PurePosixPath(name)
        windows_name = PureWindowsPath(name)
        if (
            not name
            or "\\" in name
            or posix_name.is_absolute()
            or windows_name.is_absolute()
            or windows_name.drive
            or any(part in {"", ".", ".."} for part in posix_name.parts)
            or not (member.isdir() or member.isreg())
        ):
            raise ArxivSourceException(f"Unsafe arXiv source archive member: {name!r}")

        destination = (extract_root / Path(*posix_name.parts)).resolve()
        try:
            destination.relative_to(extract_root.resolve())
        except ValueError as exc:
            raise ArxivSourceException(f"Source archive member escapes extraction directory: {name!r}") from exc
        return destination

    def _extract_source_content(self, content: bytes, clean_arxiv_id: str) -> SourceDownloadResult:
        """Identify and safely extract an arXiv source response into its cache directory."""
        target_dir = self._source_cache_path(clean_arxiv_id)
        cached_root = find_root_tex_file(target_dir)
        if cached_root:
            return SourceDownloadResult("tex", target_dir, cached_root)
        if (target_dir / ".source_pdf_only").exists():
            return SourceDownloadResult("pdf_only", target_dir)

        if content.startswith(b"%PDF-"):
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / ".source_pdf_only").touch()
            return SourceDownloadResult("pdf_only", target_dir)

        self.tex_cache_dir.mkdir(parents=True, exist_ok=True)
        staging_dir = Path(
            tempfile.mkdtemp(prefix=f"{target_dir.name}.", dir=self.tex_cache_dir)
        )
        try:
            archive = None
            try:
                archive = tarfile.open(fileobj=io.BytesIO(content), mode="r:*")
            except tarfile.ReadError:
                archive = None

            if archive is not None:
                try:
                    members = archive.getmembers()
                    destinations = [
                        (member, self._validate_archive_member(member, staging_dir))
                        for member in members
                    ]
                    for member, destination in destinations:
                        if member.isdir():
                            destination.mkdir(parents=True, exist_ok=True)
                            continue
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        extracted = archive.extractfile(member)
                        if extracted is None:
                            raise ArxivSourceException(
                                f"Unable to read source archive member: {member.name!r}"
                            )
                        with extracted, destination.open("wb") as output:
                            shutil.copyfileobj(extracted, output)
                finally:
                    archive.close()
            else:
                raw_content = content
                if content.startswith(b"\x1f\x8b"):
                    try:
                        raw_content = gzip.decompress(content)
                    except OSError as exc:
                        raise ArxivSourceException("Invalid compressed arXiv source") from exc
                try:
                    raw_content.decode("utf-8-sig")
                except UnicodeDecodeError as exc:
                    raise ArxivSourceException("Unsupported arXiv source response format") from exc
                (staging_dir / "main.tex").write_bytes(raw_content)

            if target_dir.exists():
                shutil.rmtree(target_dir)
            os.replace(staging_dir, target_dir)
        except Exception:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)
            raise

        root_tex = find_root_tex_file(target_dir)
        if root_tex is None:
            return SourceDownloadResult("no_root_tex", target_dir)
        return SourceDownloadResult("tex", target_dir, root_tex)

    async def download_source(self, arxiv_id: str) -> SourceDownloadResult:
        """Download and identify TeX source or PDF-only content from arXiv e-print."""
        clean_id = self.clean_arxiv_id(arxiv_id)
        cached_root = find_root_tex_file(self._source_cache_path(clean_id))
        if cached_root:
            return SourceDownloadResult("tex", cached_root.parent, cached_root)
        if (self._source_cache_path(clean_id) / ".source_pdf_only").exists():
            return SourceDownloadResult("pdf_only", self._source_cache_path(clean_id))

        url = f"https://arxiv.org/e-print/{quote(clean_id, safe='/')}"
        max_retries = max(1, self._settings.download_max_retries)
        await asyncio.sleep(self.rate_limit_delay)
        for attempt in range(max_retries):
            try:
                async with httpx.AsyncClient(
                    timeout=float(self.timeout_seconds),
                    follow_redirects=True,
                ) as client:
                    response = await client.get(url)
                    self._last_request_time = time.time()
                    response.raise_for_status()
                return self._extract_source_content(response.content, clean_id)
            except (httpx.TimeoutException, httpx.HTTPError) as exc:
                if attempt + 1 >= max_retries:
                    raise ArxivSourceException(
                        f"Failed to download arXiv source for {arxiv_id} after {max_retries} attempts: {exc}"
                    ) from exc
                wait_time = self._settings.download_retry_delay * (attempt + 1)
                logger.warning(
                    "arXiv source download failed for %s (attempt %s/%s): %s; retrying in %.1fs",
                    arxiv_id,
                    attempt + 1,
                    max_retries,
                    exc,
                    wait_time,
                )
                await asyncio.sleep(wait_time)
        raise ArxivSourceException(f"Failed to download arXiv source for {arxiv_id}")

    async def _get_metadata(self, url: str) -> str:
        """Retry transient API failures while pacing every metadata attempt."""
        async with self._metadata_lock:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=True) as client:
                for attempt in range(1, self._settings.api_max_retries + 1):
                    await asyncio.sleep(self.rate_limit_delay)
                    try:
                        response = await client.get(url)
                        self._last_request_time = time.time()
                        response.raise_for_status()
                        return response.text
                    except (httpx.HTTPStatusError, httpx.TransportError, httpx.TimeoutException) as exc:
                        if isinstance(exc, httpx.HTTPStatusError):
                            status = exc.response.status_code
                            if status != 429 and not 500 <= status < 600:
                                raise
                        if attempt == self._settings.api_max_retries:
                            raise PipelineException(
                                f"arXiv metadata API failed after {attempt} attempts: {exc}"
                            ) from exc
                        delay = None
                        if isinstance(exc, httpx.HTTPStatusError):
                            retry_after = exc.response.headers.get("Retry-After")
                            if retry_after:
                                try:
                                    delay = float(retry_after)
                                except ValueError:
                                    try:
                                        delay = parsedate_to_datetime(retry_after).timestamp() - time.time()
                                    except (ValueError, TypeError, OverflowError):
                                        pass
                        if delay is None or not math.isfinite(delay):
                            delay = 8.0 * (2 ** (attempt - 1)) * random.uniform(0.9, 1.1)
                        delay = max(0.0, delay)
                        logger.warning(
                            "arXiv API rate-limited/timed out; retrying in %.1fs (attempt %s/%s): %s",
                            delay, attempt, self._settings.api_max_retries, type(exc).__name__,
                        )
                        await asyncio.sleep(delay)

    async def fetch_paperts(
        self, 
        max_results: Optional[int] = None,
        start: int = 0,
        sort_by: str = "submittedDate",
        sort_order: str = "descending",
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        categories: Optional[List[str]] = None,
        id_list: Optional[List[str]] = None,
    ) -> List[ArxivPaper]: 
        """
        Fetch papers from arXiv for the requested categories or configured defaults.

        Args:
            max_results: Maximum number of papers to fetch (uses settings default if None)
            start: Starting index for pagination
            sort_by: Sort criteria (submittedDate, lastUpdatedDate, relevance)
            sort_order: Sort order (ascending, descending)
            from_date: Filter papers submitted after this date (format: YYYYMMDD)
            to_date: Filter papers submitted before this date (format: YYYYMMDD)
            categories: Optional category override; defaults to search_categories or legacy search_category

        Returns:
            List of ArxivPaper objects for the configured category
        """

        if max_results is None: 
            max_results = self.max_results
        
        normalized_id_list = [
            self.clean_arxiv_id(arxiv_id)
            for arxiv_id in (id_list or [])
            if arxiv_id and arxiv_id.strip()
        ]
        normalized_id_list = list(dict.fromkeys(normalized_id_list))

        if normalized_id_list:
            selected_categories = []
            search_query = None
        else:
            selected_categories = categories if categories is not None else self.search_categories
            selected_categories = list(dict.fromkeys(category.strip() for category in selected_categories if category.strip()))
            if not selected_categories:
                raise ValueError("At least one arXiv category must be configured or provided")

            # A single category retains the legacy query shape; multiple categories use arXiv's OR syntax.
            category_query = " OR ".join(f"cat:{category}" for category in selected_categories)
            search_query = category_query if len(selected_categories) == 1 else f"({category_query})"

            # add date filters if provided
            if from_date or to_date:
                date_from = f"{from_date}0000" if from_date else "*"
                date_to = f"{to_date}2359" if to_date else "*"
                search_query += f" AND submittedDate:[{date_from} TO {date_to}]"

        if normalized_id_list:
            params = {
                "id_list": ",".join(normalized_id_list),
                "max_results": min(max_results or len(normalized_id_list), 2000),
            }
        else:
            params = {
                "search_query": search_query,
                "start": start,
                "max_results": min(max_results, 2000),
                "sortBy": sort_by,
                "sortOrder": sort_order,
            }

        safe = ":+[]()" # preserve arXiv query operators and multi-category grouping
        url = f"{self.base_url}?{urlencode(params,quote_via=quote, safe=safe)}"

        try: 
            logger.info(f" Fetching {max_results} papers for {selected_categories} from arXiv API starting at index {start}...")

            xml_data = await self._get_metadata(url)

            papers = self._parse_response(xml_data)
            logger.info(f"fetched {len(papers)} papers from arXiv API successfully.")

            return papers
        
        except PipelineException:
            raise
        except httpx.TimeoutException as e:
            logger.error(f"arXiv API timeout: {e}")
            raise ArxivAPITimeoutError(f"arXiv API request timed out: {e}") 
        except httpx.HTTPStatusError as e:
            logger.error(f"arXiv API HTTP error: {e}")
            raise ArxivAPIException(f"arXiv API returned error {e.response.status_code}: {e}")
        except Exception as e:
            logger.error(f"Failed to fetch papers from arXiv: {e}")
            raise ArxivAPIException(f"Unexpected error fetching papers from arXiv: {e}")
    
    async def fetch_paper_by_id(self, arxiv_id: str) -> Optional[ArxivPaper]:
        """
        Fetch a specific paper by its arXiv ID.

        Args:
            arxiv_id: arXiv paper ID (e.g., "2507.17748v1" or "2507.17748")

        Returns:
            ArxivPaper object or None if not found
        """
        # cleaning the arxiv_id to remove version if present
        clean_id = arxiv_id.split("v")[0] if "v" in arxiv_id else arxiv_id
        params = { 
            "id_list": clean_id, "max_results": 1
        }
        safe = ":+[]"  # don't encode :, +, [, ] characters needed for arxiv queries
        url = f"{self.base_url}?{urlencode(params, quote_via=quote, safe=safe)}"
        
        try:
            xml_data = await self._get_metadata(url)

            papers = self._parse_response(xml_data)

            if papers:
                return papers[0]
            else:
                logger.warning(f"Paper {arxiv_id} not found")
                return None

        except PipelineException:
            raise
        except httpx.TimeoutException as e:
            logger.error(f"arXiv API timeout for paper {arxiv_id}: {e}")
            raise ArxivAPITimeoutError(f"arXiv API request timed out for paper {arxiv_id}: {e}")
        except httpx.HTTPStatusError as e:
            logger.error(f"arXiv API HTTP error for paper {arxiv_id}: {e}")
            raise ArxivAPIException(f"arXiv API returned error {e.response.status_code} for paper {arxiv_id}: {e}")
        except Exception as e:
            logger.error(f"Failed to fetch paper {arxiv_id} from arXiv: {e}")
            raise ArxivAPIException(f"Unexpected error fetching paper {arxiv_id} from arXiv: {e}")
        
    def _parse_response(self, xml_data: str) -> List[ArxivPaper]:
        """
        Parse arXiv API XML response into ArxivPaper objects.

        Args:
            xml_data: Raw XML response from arXiv API

        Returns:
            List of parsed ArxivPaper objects
        """
        try:
            root = ET.fromstring(xml_data) # parse the XML data into an ElementTree object example of element tree: <feed xmlns="http://www.w3.org/2005/Atom"> <entry> ... </entry> </feed>
            entries = root.findall("atom:entry", self.namespaces)# find all entry elements in the XML using the atom namespace
            papers = []
            for entry in entries:
                paper = self._parse_single_entry(entry)
                if paper:
                    papers.append(paper)

            return papers

        except ET.ParseError as e:
            logger.error(f"Failed to parse arXiv XML response: {e}")
            raise ArxivParseError(f"Failed to parse arXiv XML response: {e}")
        except Exception as e:
            logger.error(f"Unexpected error parsing arXiv response: {e}")
            raise ArxivParseError(f"Unexpected error parsing arXiv response: {e}")
    
    def _parse_single_entry(self, entry: ET.Element) -> Optional[ArxivPaper]:
        """
        Parse a single entry from arXiv XML response.

        Args:
            entry: XML entry element

        Returns:
            ArxivPaper object or None if parsing fails
        """
        try:
            # Extract basic metadata
            arxiv_id = self._get_arxiv_id(entry)
            if not arxiv_id:
                return None

            title = self._get_text(entry, "atom:title", clean_newlines=True)
            authors = self._get_authors(entry)
            abstract = self._get_text(entry, "atom:summary", clean_newlines=True)
            published = self._get_text(entry, "atom:published")
            categories = self._get_categories(entry)
            pdf_url = self._get_pdf_url(entry)

            return ArxivPaper(
                arxiv_id=arxiv_id,
                title=title,
                authors=authors,
                abstract=abstract,
                published_date=published,
                categories=categories,
                pdf_url=pdf_url,
            )

        except Exception as e:
            logger.error(f"Failed to parse entry: {e}")
            return None

    def _get_text(self, element: ET.Element, path: str, clean_newlines: bool = False) -> str:
        """
        Extract text from XML element safely.

        Args:
            element: Parent XML element
            path: XPath to find the text element
            clean_newlines: Whether to replace newlines with spaces

        Returns:
            Extracted text or empty string
        """
        elem = element.find(path, self.namespaces)
        if elem is None or elem.text is None:
            return ""

        text = elem.text.strip()
        return text.replace("\n", " ") if clean_newlines else text

    def _get_arxiv_id(self, entry: ET.Element) -> Optional[str]:
        """
        Extract arXiv ID from entry.

        Args:
            entry: XML entry element

        Returns:
            arXiv ID or None
        """
        id_elem = entry.find("atom:id", self.namespaces)
        if id_elem is None or id_elem.text is None:
            return None
        return id_elem.text.split("/")[-1]

    def _get_authors(self, entry: ET.Element) -> List[str]:
        """
        Extract author names from entry.

        Args:
            entry: XML entry element

        Returns:
            List of author names
        """
        authors = []
        for author in entry.findall("atom:author", self.namespaces):
            name = self._get_text(author, "atom:name")
            if name:
                authors.append(name)
        return authors

    def _get_categories(self, entry: ET.Element) -> List[str]:
        """
        Extract categories from entry.

        Args:
            entry: XML entry element

        Returns:
            List of category terms
        """
        categories = []
        for category in entry.findall("atom:category", self.namespaces):
            term = category.get("term")
            if term:
                categories.append(term)
        return categories

    def _get_pdf_url(self, entry: ET.Element) -> str:
        """
        Extract PDF URL from entry links.

        Args:
            entry: XML entry element

        Returns:
            PDF URL or empty string (always HTTPS)
        """
        for link in entry.findall("atom:link", self.namespaces):
            if link.get("type") == "application/pdf":
                url = link.get("href", "")
                # Convert HTTP to HTTPS for arXiv URLs
                if url.startswith("http://arxiv.org/"):
                    url = url.replace("http://arxiv.org/", "https://arxiv.org/")
                return url
        return ""
    
    async def download_pdf(self, paper: ArxivPaper, force_download: bool = False) -> Optional[Path]:
        """
        Download PDF for a given paper to local cache.

        Args:
            paper: ArxivPaper object containing PDF URL
            force_download: Force re-download even if file exists

        Returns:
            Path to downloaded PDF file or None if download failed
        """
        if not paper.pdf_url:
            logger.error(f"No PDF URL for paper {paper.arxiv_id}")
            return None

        pdf_path = self._get_pdf_path(paper.arxiv_id)

        # Return cached PDF if exists
        if pdf_path.exists() and not force_download:
            logger.info(f"Using cached PDF: {pdf_path.name}")
            return pdf_path

        # Download with retry
        if await self._download_with_retry(paper.pdf_url, pdf_path):
            return pdf_path
        else:
            return None

    async def download_paper_pdf(
        self, arxiv_id: str, force_download: bool = False, max_file_size_bytes: Optional[int] = None
    ) -> Optional[Path]:
        """Download an exact stored arXiv ID/version using the existing retry/cache path.

        Unlike ``fetch_paper_by_id``, this intentionally does not strip ``vN`` or
        look up the latest version before constructing the PDF URL.
        """
        if not arxiv_id or arxiv_id.strip() != arxiv_id:
            raise ValueError("A non-empty exact arXiv ID is required")

        pdf_path = self._get_pdf_path(arxiv_id)
        if pdf_path.exists() and not force_download:
            logger.info("Using cached PDF for exact arXiv ID %s", arxiv_id)
            return pdf_path

        safe_id = quote(arxiv_id, safe="/.")
        url = f"https://arxiv.org/pdf/{safe_id}.pdf"
        if await self._download_with_retry(url, pdf_path, max_file_size_bytes=max_file_size_bytes):
            return pdf_path
        return None
        
    def _get_pdf_path(self, arxiv_id: str) -> Path:
        """
        Get the local path for a PDF file.

        Args:
            arxiv_id: arXiv paper ID

        Returns:
            Path object for the PDF file
        """
        safe_filename = arxiv_id.replace("/", "_") + ".pdf"
        return self.pdf_cache_dir / safe_filename
    

    async def _download_with_retry(
        self, url: str, path: Path, max_retries: Optional[int] = None,
        max_file_size_bytes: Optional[int] = None,
    ) -> bool:
        """
        Download a file with retry logic.

        Args:
            url: URL to download from
            path: Path to save the file
            max_retries: Maximum number of retry attempts

        Returns:
            True if successful, False otherwise
        """

        if max_retries is None:
            max_retries = self._settings.download_max_retries
        logger.info(f"Downloading PDF from {url}")

        # Respect rate limits
        await asyncio.sleep(self.rate_limit_delay)

        for attempt in range(max_retries):
            try:
                async with httpx.AsyncClient(
                    timeout=float(self.timeout_seconds), follow_redirects=True
                ) as client:
                    async with client.stream("GET", url) as response:
                        response.raise_for_status()
                        content_length = response.headers.get("content-length")
                        if max_file_size_bytes is not None and content_length:
                            if int(content_length) > max_file_size_bytes:
                                raise ValueError("PDF exceeds configured maximum file size")
                        bytes_written = 0
                        with open(path, "wb") as f:
                            async for chunk in response.aiter_bytes():
                                bytes_written += len(chunk)
                                if max_file_size_bytes is not None and bytes_written > max_file_size_bytes:
                                    raise ValueError("PDF exceeds configured maximum file size")
                                f.write(chunk)
                logger.info(f"Successfully downloaded to {path.name}")
                return True

            except httpx.TimeoutException as e:
                if attempt < max_retries - 1:
                    wait_time = self._settings.download_retry_delay * (attempt + 1)  # Exponential backoff means that the wait time increases with each retry attempt. For example, if the base delay is 5 seconds, the first retry will wait for 5 seconds, the second retry will wait for 10 seconds, and so on.
                    logger.warning(f"PDF download timeout (attempt {attempt + 1}/{max_retries}): {e}")
                    logger.info(f"Retrying in {wait_time}s...")
                    await asyncio.sleep(wait_time)
                else:
                    if path.exists():
                        path.unlink()
                    logger.error(f"PDF download failed after {max_retries} attempts due to timeout: {e}")
                    raise PDFDownloadTimeoutError(f"PDF download timed out after {max_retries} attempts: {e}")
            except httpx.HTTPError as e:
                if attempt < max_retries - 1:
                    wait_time = 5 * (attempt + 1)  # Exponential backoff
                    logger.warning(f"Download failed (attempt {attempt + 1}/{max_retries}): {e}")
                    logger.info(f"Retrying in {wait_time}s...")
                    await asyncio.sleep(wait_time)
                else:
                    if path.exists():
                        path.unlink()
                    logger.error(f"Failed after {max_retries} attempts: {e}")
                    raise PDFDownloadException(f"PDF download failed after {max_retries} attempts: {e}")
            except Exception as e:
                if path.exists():
                    path.unlink()
                logger.error(f"Unexpected download error: {e}")
                raise PDFDownloadException(f"Unexpected error during PDF download: {e}")

        # Clean up partial download
        if path.exists():
            path.unlink()

        return False
