import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from src.config import Settings, get_settings
from dateutil import parser as date_parser
from sqlalchemy import select
from sqlalchemy.orm import Session
from src.models.paper import Paper
from src.exception import MetadataFetchingException, PipelineException
from src.respositories.paper import PaperRepository
from src.respositories.paper_insight import PaperInsightRepository
from src.schema.arxiv.paper import ArxivPaper, PaperCreate
from src.schema.pdf_parser.models import ArxivMetadata, ParsedPaper, PdfContent
from src.services.arxiv.client import ArxivClient
from src.services.pdf_parser.parser import PDFParserService
from src.services.parsed_content import serialize_parsed_content
from src.services.paper_insights import PaperInsightsExtractor

logger = logging.getLogger(__name__)


class MetadataFetcher:
    """
    Service for fetching arXiv papers with PDF processing and database storage.
    """

    def __init__(
        self,
        arxiv_client: ArxivClient,
        pdf_parser: PDFParserService,
        pdf_cache_dir: Optional[Path] = None,
        max_concurrent_downloads: int = 5,
        max_concurrent_parsing: int = 3,
        settings: Optional[Settings] = None,
        insights_extractor: PaperInsightsExtractor | None = None,
        opensearch_client=None,
    ):
        self.arxiv_client = arxiv_client
        self.pdf_parser = pdf_parser
        self.opensearch_client = opensearch_client
        self.pdf_cache_dir = pdf_cache_dir or self.arxiv_client.pdf_cache_dir
        self.max_concurrent_downloads = max_concurrent_downloads
        self.max_concurrent_parsing = max_concurrent_parsing
        self.settings = settings or get_settings()
        self.insights_extractor = insights_extractor

    async def fetch_and_process_papers(
        self,
        max_results: Optional[int] = None,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        process_pdfs: bool = True,
        store_to_db: bool = True,
        db_session: Optional[Session] = None,
        categories: Optional[List[str]] = None,
        start: int = 0,
        id_list: Optional[List[str]] = None,
        generate_insights: bool = True,
        selected_papers: Optional[List[ArxivPaper]] = None,
        # index_to_opensearch: bool = False,
    ) -> Dict[str, Any]:
        """
        Fetch papers from arXiv, process PDFs, and store to database.

        :param max_results: Maximum papers to fetch
        :param from_date: Filter papers from this date (YYYYMMDD)
        :param to_date: Filter papers to this date (YYYYMMDD)
        :param categories: Optional arXiv category override
        :param start: Starting arXiv result offset for pagination
        :param process_pdfs: Whether to download and parse PDFs
        :param store_to_db: Whether to store results in database
        :param db_session: Database session (required if store_to_db=True)
        :param generate_insights: Whether to run optional LLM-based enrichment
        :type max_results: Optional[int]
        :type from_date: Optional[str]
        :type to_date: Optional[str]
        :type process_pdfs: bool
        :type store_to_db: bool
        :type db_session: Optional[Session]
        :returns: Dictionary with processing results and statistics
        :rtype: Dict[str, Any]
        """

        results = {
            "papers_fetched": 0,
            "pdfs_downloaded": 0,
            "pdfs_parsed": 0,
            "papers_parsed": 0,
            "tex_sources_downloaded": 0,
            "tex_parsed_count": 0,
            "pdf_fallback_count": 0,
            "papers_stored": 0,
            "papers_indexed": 0,
            "insights_generated": 0,
            "insights_failed": 0,
            "errors": [],
            "processing_time": 0,
        }

        start_time = datetime.now()

        try:
            # Step 1: Fetch paper metadata from arXiv
            papers = selected_papers if selected_papers is not None else await self.arxiv_client.fetch_paperts(
                max_results=max_results,
                start=start,
                from_date=from_date,
                to_date=to_date,
                sort_by="submittedDate",
                sort_order="descending",
                categories=categories,
                id_list=id_list,
            )

            results["papers_fetched"] = len(papers)
            results["arxiv_ids"] = [paper.arxiv_id for paper in papers]

            if not papers:
                logger.warning("No papers found")
                return results

            # Step 2: Parse full text from TeX source, with PDF fallback, if requested.
            pdf_results = {}
            if process_pdfs:
                papers_to_process = papers
                if store_to_db and db_session:
                    paper_repo = PaperRepository(db_session)
                    papers_to_process = []
                    for paper in papers:
                        existing = paper_repo.get_by_arxiv_id(paper.arxiv_id)
                        already_has_full_text = bool(existing and existing.pdf_processed and existing.raw_text)
                        if already_has_full_text:
                            continue
                        papers_to_process.append(paper)
                pdf_results = await self._process_pdfs_batch(papers_to_process) if papers_to_process else {
                    "downloaded": 0,
                    "parsed": 0,
                    "pdf_parsed_count": 0,
                    "tex_sources_downloaded": 0,
                    "tex_parsed_count": 0,
                    "pdf_fallback_count": 0,
                    "parsed_papers": {},
                    "errors": [],
                }
                results["pdfs_downloaded"] = pdf_results["downloaded"]
                results["pdfs_parsed"] = pdf_results.get(
                    "pdf_parsed_count", pdf_results.get("parsed", 0)
                )
                results["papers_parsed"] = pdf_results["parsed"]
                results["tex_sources_downloaded"] = pdf_results.get("tex_sources_downloaded", 0)
                results["tex_parsed_count"] = pdf_results.get("tex_parsed_count", 0)
                results["pdf_fallback_count"] = pdf_results.get("pdf_fallback_count", 0)
                results["errors"].extend(pdf_results["errors"])

            # Step 3: Store to database if requested
            if store_to_db and db_session:
                logger.info("Step 3: Storing papers to database...")
                stored_count = self._store_papers_to_db(papers, pdf_results.get("parsed_papers", {}), db_session)
                results["papers_stored"] = stored_count
                if stored_count and self.opensearch_client is not None:
                    ids = [paper.arxiv_id for paper in papers]
                    saved_ids = set(db_session.scalars(select(Paper.arxiv_id).where(Paper.arxiv_id.in_(ids))))
                    self.opensearch_client.ensure_abstract_chunks([paper for paper in papers if paper.arxiv_id in saved_ids])
                if generate_insights and self.insights_extractor is not None:
                    insight_counts = await self._enrich_papers(
                        papers,
                        pdf_results.get("parsed_papers", {}),
                        db_session,
                    )
                    results.update(insight_counts)
                    logger.info(
                        "Paper insights enrichment: %s generated, %s failed",
                        insight_counts["insights_generated"],
                        insight_counts["insights_failed"],
                    )
            elif store_to_db:
                logger.warning("Database storage requested but no session provided")
                results["errors"].append("Database session not provided for storage")

            # # Step 4: Index in OpenSearch if requested
            # if index_to_opensearch and self.opensearch_client:
            #     logger.info("Step 4: Indexing papers in OpenSearch...")
            #     indexed_count = await self._index_papers_to_opensearch(papers, pdf_results.get("parsed_papers", {}))
            #     results["papers_indexed"] = indexed_count
            # elif index_to_opensearch and not self.opensearch_client:
            #     logger.warning("OpenSearch indexing requested but no client provided")
            #     results["errors"].append("OpenSearch client not provided for indexing")
            # Calculate total processing time
            processing_time = (datetime.now() - start_time).total_seconds()
            results["processing_time"] = processing_time

            # Simple logging summary
            logger.info(
                "Pipeline completed in %.1fs: %s papers, %s TeX parses, %s PDF fallbacks, %s PDF downloads, %s errors",
                processing_time,
                results["papers_fetched"],
                results["tex_parsed_count"],
                results["pdf_fallback_count"],
                results["pdfs_downloaded"],
                len(results["errors"]),
            )

            if results["errors"]:
                logger.warning("Errors summary:")
                for i, error in enumerate(results["errors"][:5], 1):  # Show first 5 errors
                    logger.warning(f"  {i}. {error}")
                if len(results["errors"]) > 5:
                    logger.warning(f"  ... and {len(results['errors']) - 5} more errors")

            return results

        except Exception as e:
            logger.error(f"Pipeline error: {e}")
            results["errors"].append(f"Pipeline error: {str(e)}")
            raise PipelineException(f"Pipeline execution failed: {e}") from e

    async def _enrich_papers(
        self,
        papers: List[ArxivPaper],
        parsed_papers: Dict[str, ParsedPaper],
        db_session: Session,
    ) -> dict[str, int]:
        """Enrich newly ingested papers without making enrichment a pipeline dependency."""
        repository = PaperInsightRepository(db_session)
        generated = 0
        failed = 0
        for paper in papers:
            try:
                if repository.get_by_arxiv_id(paper.arxiv_id) is not None:
                    continue
                parsed = parsed_papers.get(paper.arxiv_id)
                pdf_content = parsed.pdf_content if parsed else None
                if pdf_content is None:
                    pdf_content = PaperRepository(db_session).get_by_arxiv_id(paper.arxiv_id)
                if not pdf_content or not (pdf_content.raw_text or pdf_content.sections):
                    logger.info("Deferring insights for %s until full text is available", paper.arxiv_id)
                    continue
                insights = await self.insights_extractor.extract(
                    title=paper.title,
                    abstract=paper.abstract,
                    raw_text=pdf_content.raw_text if pdf_content else "",
                    sections=pdf_content.sections if pdf_content else [],
                )
                repository.save(
                    paper.arxiv_id,
                    insights.model_dump(mode="json"),
                )
                generated += 1
            except Exception:
                failed += 1
                logger.warning(
                    "Paper insight enrichment failed for %s; paper ingestion remains successful",
                    paper.arxiv_id,
                    exc_info=True,
                )
        return {"insights_generated": generated, "insights_failed": failed}

    async def _process_pdfs_batch(self, papers: List[ArxivPaper]) -> Dict[str, Any]:
        """
        Process PDFs for a batch of papers with async concurrency.

        Uses overlapping download+parse pipeline:
        - Downloads happen concurrently (up to max_concurrent_downloads)
        - As each download completes, parsing starts immediately
        - Multiple PDFs can be parsing while others are still downloading

        This is optimal for production workloads like 100 papers/day.

        Args:
            papers: List of ArxivPaper objects

        Returns:
            Dictionary with processing results and statistics
        """
        results = {
            "downloaded": 0,
            "parsed": 0,
            "pdf_parsed_count": 0,
            "tex_sources_downloaded": 0,
            "tex_parsed_count": 0,
            "pdf_fallback_count": 0,
            "parsed_papers": {},
            "errors": [],
            "download_failures": [],
            "parse_failures": [],
        }

        logger.info(f"Starting async TeX-first pipeline for {len(papers)} papers...")
        logger.info(f"Concurrent source pipelines: {self.max_concurrent_downloads}")
        logger.info(f"Concurrent parsing: {self.max_concurrent_parsing}")

        # Create semaphores for controlled concurrency
        download_semaphore = asyncio.Semaphore(self.max_concurrent_downloads)
        parse_semaphore = asyncio.Semaphore(self.max_concurrent_parsing)

        # Start all download+parse pipelines concurrently
        pipeline_tasks = [self._download_and_parse_pipeline(paper, download_semaphore, parse_semaphore) for paper in papers]

        # Wait for all pipelines to complete
        pipeline_results = await asyncio.gather(*pipeline_tasks, return_exceptions=True)

        # Process results with detailed error tracking
        for paper, result in zip(papers, pipeline_results):
            if isinstance(result, Exception):
                error_msg = f"Pipeline error for {paper.arxiv_id}: {str(result)}"
                logger.error(error_msg)
                results["errors"].append(error_msg)
            elif result:
                # # Result is tuple: (download_success, parsed_paper)
                # download_success, parsed_paper = result
                # check if resuylt is tuple before unpacking 
                # handle AirflowTaskTerminated and other non-tuple results 
                if isinstance(result, tuple) and len(result) == 2:
                    download_success, parsed_paper = result
                else:
                    # result is not tuple could be airflowTaskTermainal or other error 
                    error_msg = f"Pipeline error for {paper.arxiv_id}: Unexpected result type {type(result)}"
                    logger.error(error_msg)
                    results["errors"].append(error_msg)
                    continue

                if download_success:
                    if parsed_paper:
                        results["parsed"] += 1
                        results["parsed_papers"][paper.arxiv_id] = parsed_paper
                        content_metadata = parsed_paper.pdf_content.metadata
                        source_format = content_metadata.get("source_format")
                        if source_format == "tex":
                            results["tex_sources_downloaded"] += 1
                            results["tex_parsed_count"] += 1
                        elif source_format == "pdf":
                            results["downloaded"] += 1
                            results["pdf_parsed_count"] += 1
                        if content_metadata.get("pdf_fallback"):
                            results["pdf_fallback_count"] += 1
                    else:
                        # Download succeeded but parsing failed
                        results["parse_failures"].append(paper.arxiv_id)
                else:
                    # Download failed
                    results["download_failures"].append(paper.arxiv_id)
            else:
                # No result returned (shouldn't happen but handle gracefully)
                results["download_failures"].append(paper.arxiv_id)

        # Simple processing summary
        logger.info(
            "Paper source processing: %s TeX parsed, %s PDF downloads, %s PDF fallbacks, %s total parsed",
            results["tex_parsed_count"],
            results["downloaded"],
            results["pdf_fallback_count"],
            results["parsed"],
        )

        if results["download_failures"]:
            logger.warning(f"Download failures: {len(results['download_failures'])}")

        if results["parse_failures"]:
            logger.warning(f"Parse failures: {len(results['parse_failures'])}")

        # Add specific failure info to general errors list for backward compatibility
        if results["download_failures"]:
            results["errors"].extend([f"Download failed: {arxiv_id}" for arxiv_id in results["download_failures"]])
        if results["parse_failures"]:
            results["errors"].extend([f"PDF parse failed: {arxiv_id}" for arxiv_id in results["parse_failures"]])

        return results

    async def _download_and_parse_pipeline(
        self, paper: ArxivPaper, download_semaphore: asyncio.Semaphore, parse_semaphore: asyncio.Semaphore
    ) -> tuple:
        """
        Download and parse one paper, preferring TeX source and falling back to PDF.

        Returns:
            Tuple of (source_processing_success: bool, parsed_paper: Optional[ParsedPaper])
        """
        download_success = False
        parsed_paper = None

        try:
            # Step 1: Fetch and parse TeX source, falling back to PDF when needed.
            async with download_semaphore, parse_semaphore:
                logger.debug("Starting TeX-first source processing: %s", paper.arxiv_id)
                pdf_content = await self.pdf_parser.parse_paper(
                    paper.arxiv_id,
                    self.arxiv_client,
                    pdf_url=paper.pdf_url,
                    max_file_size_bytes=self.settings.pdf_parser.max_file_size_mb * 1024 * 1024,
                )

                if pdf_content:
                    download_success = True
                    # Create ArxivMetadata from the paper
                    arxiv_metadata = ArxivMetadata(
                        title=paper.title,
                        authors=paper.authors,
                        abstract=paper.abstract,
                        arxiv_id=paper.arxiv_id,
                        categories=paper.categories,
                        published_date=paper.published_date,
                        pdf_url=paper.pdf_url,
                    )

                    # Combine into ParsedPaper
                    parsed_paper = ParsedPaper(arxiv_metadata=arxiv_metadata, pdf_content=pdf_content)
                    logger.debug(
                        "Parse complete: %s from %s - %s chars extracted",
                        paper.arxiv_id,
                        pdf_content.metadata.get("source_format", "unknown"),
                        len(pdf_content.raw_text),
                    )
                else:
                    logger.warning(
                        "Source parsing failed for %s, continuing with metadata only",
                        paper.arxiv_id,
                    )

        except Exception as e:
            logger.error(f"Pipeline error for {paper.arxiv_id}: {e}")
            raise MetadataFetchingException(f"Pipeline error for {paper.arxiv_id}: {e}") from e

        return (download_success, parsed_paper)

    def _serialize_parsed_content(self, parsed_paper: ParsedPaper) -> Dict[str, Any]:
        """
        Serialize ParsedPaper content for database storage.

        :param parsed_paper: ParsedPaper object with PDF content
        :type parsed_paper: ParsedPaper
        :returns: Dictionary with serialized content for database storage
        :rtype: Dict[str, Any]
        """
        return serialize_parsed_content(parsed_paper)

    def _store_papers_to_db(
        self,
        papers: List[ArxivPaper],
        parsed_papers: Dict[str, ParsedPaper],
        db_session: Session,
    ) -> int:
        """
        Store papers and parsed content to database with comprehensive content storage.

        Args:
            papers: List of ArxivPaper metadata
            parsed_papers: Dictionary of parsed PDF content by arxiv_id
            db_session: Database session

        Returns:
            Number of papers stored successfully
        """
        paper_repo = PaperRepository(db_session)
        stored_count = 0

        for paper in papers:
            try:
                # Get parsed content if available
                parsed_paper = parsed_papers.get(paper.arxiv_id)

                # Base paper data
                published_date = (
                    date_parser.parse(paper.published_date) if isinstance(paper.published_date, str) else paper.published_date
                )
                paper_data = {
                    "arxiv_id": paper.arxiv_id,
                    "title": paper.title,
                    "authors": paper.authors,
                    "abstract": paper.abstract,
                    "categories": paper.categories,
                    "published_date": published_date,
                    "pdf_url": paper.pdf_url,
                }

                # Add parsed content if available
                if parsed_paper:
                    parsed_content = self._serialize_parsed_content(parsed_paper)
                    paper_data.update(parsed_content)
                    logger.debug(
                        f"Storing paper {paper.arxiv_id} with parsed content ({len(parsed_content.get('raw_text', '')) if parsed_content.get('raw_text') else 0} chars)"
                    )
                else:
                    # No parsed content - just store metadata
                    # Omit parsed-content fields so an upsert cannot erase a previously parsed PDF.
                    logger.debug(f"Storing paper {paper.arxiv_id} with metadata only")

                paper_create = PaperCreate(**paper_data)
                stored_paper = paper_repo.upsert(paper_create)

                if stored_paper:
                    stored_count += 1
                    content_info = "with parsed content" if parsed_paper else "metadata only"
                    logger.debug(f"Stored paper {paper.arxiv_id} to database ({content_info})")

            except Exception as e:
                logger.error(f"Failed to store paper {paper.arxiv_id}: {e}")

        # Commit all changes
        try:
            db_session.commit()
            logger.info(f"Committed {stored_count} papers to database with full content storage")
        except Exception as e:
            logger.error(f"Failed to commit papers to database: {e}")
            db_session.rollback()
            stored_count = 0

        return stored_count
    
    # def _index_papers_to_opensearch(
    #     self,
    #     papers: List[ArxivPaper],
    #     parsed_papers: Dict[str, ParsedPaper],
    # ) -> int:
    #     """
    #     Index papers to OpenSearch for full-text search.

    #     Args:
    #         papers: List of ArxivPaper metadata
    #         parsed_papers: Dictionary of parsed PDF content by arxiv_id

    #     Returns:
    #         Number of papers successfully indexed
    #     """
    #     indexed_count = 0

    #     for paper in papers:
    #         try:
    #             # Get parsed content if available
    #             parsed_paper = parsed_papers.get(paper.arxiv_id)

    #             # Prepare data for OpenSearch
    #             opensearch_data = {
    #                 "arxiv_id": paper.arxiv_id,
    #                 "title": paper.title,
    #                 "authors": paper.authors if isinstance(paper.authors, str) else ", ".join(paper.authors),
    #                 "abstract": paper.abstract,
    #                 "categories": paper.categories,
    #                 "pdf_url": paper.pdf_url,
    #                 "published_date": paper.published_date.isoformat()
    #                 if hasattr(paper.published_date, "isoformat")
    #                 else str(paper.published_date),
    #             }

    #             # Add parsed content if available
    #             if parsed_paper and parsed_paper.pdf_content:
    #                 max_text_size = self.settings.opensearch.max_text_size
    #                 opensearch_data["raw_text"] = parsed_paper.pdf_content.raw_text[:max_text_size]
    #             else:
    #                 opensearch_data["raw_text"] = ""

    #             # Index to OpenSearch
    #             if self.opensearch_client.index_paper(opensearch_data):
    #                 indexed_count += 1
    #                 logger.debug(f"Indexed paper {paper.arxiv_id} to OpenSearch")
    #             else:
    #                 logger.warning(f"Failed to index paper {paper.arxiv_id} to OpenSearch")

    #         except Exception as e:
    #             logger.error(f"Error indexing paper {paper.arxiv_id} to OpenSearch: {e}")

    #     logger.info(f"Indexed {indexed_count}/{len(papers)} papers to OpenSearch")
    #     return indexed_count


def make_metadata_fetcher(
    arxiv_client: ArxivClient,
    pdf_parser: PDFParserService,
    pdf_cache_dir: Optional[Path] = None,
    settings: Optional[Settings] = None,
) -> MetadataFetcher:
    """Create MetadataFetcher instance with configuration settings.

    :param arxiv_client: Client for arXiv API operations
    :param pdf_parser: Service for parsing PDF documents
    :param pdf_cache_dir: Directory for caching downloaded PDFs
    :param settings: Application settings instance (uses default if None)
    :type arxiv_client: ArxivClient
    :type pdf_parser: PDFParserService
    :type pdf_cache_dir: Optional[Path]
    :type settings: Optional[Settings]
    :returns: Configured MetadataFetcher instance
    :rtype: MetadataFetcher
    """

    if settings is None:
        settings = get_settings()

    arxiv_settings = settings.arxiv
    from src.services.llm.factory import make_llm_client
    from src.services.opensearch.factory import make_opensearch_client_fresh

    insights_extractor = PaperInsightsExtractor(
        make_llm_client(),
        model=getattr(settings, "insight_model", settings.selected_llm_model),
        generation_timeout_seconds=settings.deep_dive.generation_timeout_seconds,
    )


    return MetadataFetcher(
        arxiv_client=arxiv_client,
        pdf_parser=pdf_parser,
        opensearch_client=make_opensearch_client_fresh(settings),
        pdf_cache_dir=pdf_cache_dir,
        max_concurrent_downloads=arxiv_settings.max_concurrent_downloads,
        max_concurrent_parsing=arxiv_settings.max_concurrent_parsing,
        settings=settings,
        insights_extractor=insights_extractor,
    )
