import asyncio
import re
from typing import Literal
from src.dependencies import OptionalUserDep, CurrentUserDep
from src.services.paper_votes import change_vote, vote_states, ranked_feed, preferences

from datetime import date

from fastapi import APIRouter, Depends , HTTPException, Path, Query
from fastapi.responses import FileResponse
from fastapi import Request
from src.services.paper_thumbnail import ARXIV_ID_PATTERN, get_thumbnail
from sqlalchemy.orm import Session
from src.dependencies import (
    ArxivDep, CacheDep, EmbeddingsDep, LangfuseDep, OllamaDep, OpenSearchDep,
    PDFParserDep, SessionDep, SettingsDep,
)
from src.services.paper_insights import PaperInsightsExtractor
from src.dependencies import consume_user_credit, credit_on_success, get_current_user
from src.schema.api.ask import PaperAskRequest, PaperAskResponse
from src.schema.api.deep_dive import PaperDeepDiveRequest, PaperDeepDiveResponse, PaperPreparationResponse
from src.schema.api.project_match import ProjectMatchRequest, ProjectMatchResponse
from src.schema.api.research_radar import ResearchRadarRequest, ResearchRadarResponse
from src.schema.arxiv.paper import PaperIngestResponse, PaperResponse, PaperSearchResponse
from src.schema.api.search import MetadataDiscoveryResponse
from src.schema.api.paper_insights import (
    stored_benchmarks,
    PaperInsightsData,
    PaperInsightsResponse,
    TasksSummaryResponse,
)
from src.respositories.paper import PaperRepository 
from src.services.metadata_discovery import MetadataDiscoveryService
from src.services.metadata_fetcher import make_metadata_fetcher
from src.services.metadata_indexing import MetadataIndexingService
from src.services.paper_scoped_rag import (
    PaperGenerationUnavailableError,
    PaperNotFoundError,
    PaperNotIndexedError,
    PaperScopedRAGService,
    PaperSearchUnavailableError,
)
from src.services.langfuse.tracer import RAGTracer
from src.respositories.paper_brief import PaperBriefRepository
from src.respositories.paper_insight import PaperInsightRepository
from src.services.indexing.hybrid_indexer import HybridIndexingService
from src.services.indexing.text_chunker import TextChunker
from src.services.paper_preparation import (
    PaperPreparationDownloadError,
    PaperPreparationIndexingError,
    PaperPreparationNotFoundError,
    PaperPreparationParsingError,
    PaperPreparationService,
    PaperPreparationStorageError,
)
from src.services.paper_deep_dive import (
    PaperDeepDiveGenerationUnavailableError,
    PaperDeepDiveGenerationTimeoutError,
    PaperDeepDiveInsufficientEvidenceError,
    PaperDeepDiveNotFoundError,
    PaperDeepDiveNotPreparedError,
    PaperDeepDivePersistenceError,
    PaperDeepDiveSearchUnavailableError,
    PaperDeepDiveService,
)
from src.services.project_paper_match import ProjectMatchSearchUnavailableError, ProjectPaperMatchService
from src.services.research_radar import ResearchRadarService, ResearchRadarUnavailableError
from src.middleware import rate_limit

router = APIRouter(prefix = "/papers", tags=["Papers"])
_INSIGHT_GENERATION_LOCKS: dict[str, asyncio.Lock] = {}


@router.get("/thumbnail", dependencies=[Depends(rate_limit("browse"))])
async def paper_thumbnail(
    db: SessionDep,
    arxiv: ArxivDep,
    arxiv_id: str = Query(pattern=f"^{ARXIV_ID_PATTERN}$", max_length=80),
) -> FileResponse:
    """Render a known paper's first page without consuming an AI credit."""
    if PaperRepository(db).get_by_arxiv_id(arxiv_id) is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    try:
        preview = await get_thumbnail(arxiv_id, arxiv)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Paper preview is temporarily unavailable") from exc
    return FileResponse(preview, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


def _paper_insights_response(arxiv_id: str, record) -> PaperInsightsResponse:
    content = PaperInsightsData.model_validate(
        {
            "triage": record.triage or {},
            "code_repositories": record.code_repositories or [],
            "benchmarks": list(stored_benchmarks(record.benchmarks)),
            "reproducibility_specs": record.reproducibility_specs or {},
            "key_equations": record.key_equations or [],
            "methods": getattr(record, "methods", None) or [],
            "huggingface_links": getattr(record, "huggingface_links", None) or [],
        }
    )
    return PaperInsightsResponse(
        arxiv_id=arxiv_id,
        created_at=record.created_at.isoformat() if record.created_at else None,
        updated_at=record.updated_at.isoformat() if record.updated_at else None,
        **content.model_dump(),
    )


@router.get("/{arxiv_id}/insights", response_model=PaperInsightsResponse)
def get_paper_insights(arxiv_id: str, db: SessionDep) -> PaperInsightsResponse:
    """Return cached structured insights for a paper."""
    record = PaperInsightRepository(db).get_by_arxiv_id(arxiv_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "paper_insights_not_found", "message": "No insights have been generated for this paper."},
        )
    return _paper_insights_response(arxiv_id, record)


@router.post(
    "/{arxiv_id}/insights/generate",
    response_model=PaperInsightsResponse,
    dependencies=[Depends(get_current_user), Depends(rate_limit("llm"))],
)
async def generate_paper_insights(
    arxiv_id: str,
    db: SessionDep,
    ollama: OllamaDep,
    settings: SettingsDep,
    force_refresh: bool = Query(default=False),
) -> PaperInsightsResponse:
    """Generate and cache structured insights for an existing paper."""
    paper = PaperRepository(db).get_by_arxiv_id(arxiv_id)
    if paper is None:
        raise HTTPException(status_code=404, detail=f"Paper {arxiv_id!r} was not found")
    repository = PaperInsightRepository(db)
    lock = _INSIGHT_GENERATION_LOCKS.setdefault(arxiv_id, asyncio.Lock())
    async with lock:
        if not force_refresh:
            cached = repository.get_by_arxiv_id(arxiv_id)
            if cached is not None:
                return _paper_insights_response(arxiv_id, cached)
        if not (paper.raw_text or paper.sections):
            raise HTTPException(status_code=409, detail="Prepare the paper before generating full-text insights")
        extractor = PaperInsightsExtractor(
            ollama,
            model=getattr(settings, "insight_model", settings.selected_llm_model),
            generation_timeout_seconds=settings.deep_dive.generation_timeout_seconds,
        )
        try:
            insights = await extractor.extract(
                title=paper.title,
                abstract=paper.abstract or "",
                raw_text=paper.raw_text or "",
                sections=paper.sections or [],
            )
        except asyncio.TimeoutError as exc:
            raise HTTPException(
                status_code=504,
                detail={"code": "insight_generation_timeout", "message": "Paper insight generation timed out."},
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "insight_generation_unavailable", "message": "Paper insights could not be generated."},
            ) from exc
        try:
            record = repository.save(arxiv_id, insights.model_dump(mode="json"))
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "insight_persistence_unavailable", "message": "Paper insights could not be saved."},
            ) from exc
        return _paper_insights_response(arxiv_id, record)


@router.get("/", response_model=PaperSearchResponse)
def list_paper(
    db: SessionDep,
    user: OptionalUserDep = None,
    limit: int = Query(default=100, ge=1, le=100, description="Number of papers to return (default: 100, max: 1000)"),
    offset: int = Query(default=0, ge=0, description="Number of papers to skip (default: 0)"),
) -> PaperSearchResponse: 
    """Get a list of Papers with pagination"""
    paper_repo = PaperRepository(db)
    papers = paper_repo.get_all(limit=limit, offset=offset)
    total_count = paper_repo.get_count()
    summaries = PaperInsightRepository(db).get_summaries_by_arxiv_ids(
        [paper.arxiv_id for paper in papers]
    )
    states = vote_states(db, [p.arxiv_id for p in papers], user)
    responses = [
        PaperResponse.model_validate(paper).model_copy(
            update={**states.get(paper.arxiv_id, {}), "insight_summary": summaries.get(paper.arxiv_id)}
        )
        for paper in papers
    ]
    return PaperSearchResponse(papers=responses, total=total_count)


@router.get("/discover", response_model=MetadataDiscoveryResponse)
def discover_papers(
    db: SessionDep,
    opensearch: OpenSearchDep,
    user: OptionalUserDep = None,
    with_code: bool = False,
    ranking: Literal["default", "trending", "top"] = "default",
    window: Literal["all", "week"] = "all",
    query: str = Query(default="", max_length=500),
    categories: list[str] | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    size: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> MetadataDiscoveryResponse:
    """Search paper-level metadata with BM25; empty query lists newest papers."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must be on or before date_to")
    try:
        if ranking == "default" and not with_code:
            result = MetadataDiscoveryService(opensearch).search(
                query=query, size=size, from_=offset, categories=categories, date_from=date_from, date_to=date_to
            )
        else:
            result = ranked_feed(db, ranking, window, query, categories, date_from, date_to, offset, size, with_code=with_code)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Paper discovery search is currently unavailable") from exc
    summaries = PaperInsightRepository(db).get_summaries_by_arxiv_ids(
        [hit["arxiv_id"] for hit in result["hits"]]
    )
    states = vote_states(db, [hit["arxiv_id"] for hit in result["hits"]], user)
    hydrated_hits = [
        {**hit, **states.get(hit["arxiv_id"], {}), "insight_summary": summaries.get(hit["arxiv_id"])}
        for hit in result["hits"]
    ]
    return MetadataDiscoveryResponse(
        query=query,
        total=result["total"],
        size=size,
        **{"from": offset},
        papers=hydrated_hits,
    )


@router.get("/tasks/summary", response_model=TasksSummaryResponse)
def get_tasks_summary(db: SessionDep) -> TasksSummaryResponse:
    """Aggregate benchmark results by normalized task and dataset."""
    return PaperInsightRepository(db).get_tasks_summary()


@router.post(
    "/ingest/{arxiv_id}",
    response_model=PaperIngestResponse,
    dependencies=[Depends(rate_limit("paper"))],
)
async def ingest_paper_on_demand(
    arxiv_id: str,
    db: SessionDep,
    arxiv: ArxivDep,
    pdf_parser: PDFParserDep,
    embeddings: EmbeddingsDep,
    opensearch: OpenSearchDep,
    settings: SettingsDep,
) -> PaperIngestResponse:
    """Fetch, persist, enrich, and index one arXiv paper on demand."""
    if not re.fullmatch(r"\d{4}\.\d{4,5}(?:v[1-9]\d*)?", arxiv_id):
        raise HTTPException(status_code=422, detail="Invalid arXiv ID format")

    repository = PaperRepository(db)
    existing = repository.get_by_arxiv_id_family(arxiv_id)
    if existing is not None:
        base_id = re.sub(r"v\d+$", "", arxiv_id, flags=re.IGNORECASE)
        chunk_ids = [arxiv_id, existing.arxiv_id, base_id]
        has_chunks = any(
            bool(opensearch.get_chunks_by_paper(candidate, limit=1, raise_errors=True))
            for candidate in dict.fromkeys(chunk_ids)
        )
        if has_chunks:
            summary = PaperInsightRepository(db).get_summaries_by_arxiv_ids(
                [existing.arxiv_id]
            ).get(existing.arxiv_id)
            response = PaperResponse.model_validate(existing).model_copy(
                update={"insight_summary": summary}
            )
            return PaperIngestResponse(status="already_indexed", **response.model_dump())

    fetcher = make_metadata_fetcher(arxiv, pdf_parser, settings=settings)
    try:
        results = await fetcher.fetch_and_process_papers(
            max_results=1,
            process_pdfs=True,
            store_to_db=True,
            db_session=db,
            id_list=[arxiv_id],
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "arxiv_ingestion_failed", "message": str(exc)},
        ) from exc

    stored = repository.get_by_arxiv_id_family(arxiv_id)
    if stored is None:
        raise HTTPException(status_code=404, detail="Paper was not returned by arXiv")

    chunker = TextChunker(
        chunk_size=settings.chunking.chunk_size,
        overlap_size=settings.chunking.overlap_size,
        min_chunk_size=settings.chunking.min_chunk_size,
    )
    indexer = HybridIndexingService(chunker, embeddings, opensearch)
    paper_data = {
        "id": str(stored.id),
        "arxiv_id": stored.arxiv_id,
        "title": stored.title,
        "authors": stored.authors,
        "abstract": stored.abstract,
        "categories": stored.categories,
        "published_date": stored.published_date,
        "raw_text": stored.raw_text,
        "sections": stored.sections,
    }
    try:
        indexing = await indexer.index_paper(paper_data)
        metadata_indexed = MetadataIndexingService(opensearch).index_paper(stored)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "paper_indexing_failed", "message": str(exc)},
        ) from exc
    if indexing["chunks_indexed"] == 0 and not stored.raw_text:
        raise HTTPException(
            status_code=503,
            detail={"code": "paper_not_indexed", "message": "No chunks were indexed for the paper"},
        )
    if not metadata_indexed:
        raise HTTPException(
            status_code=503,
            detail={"code": "paper_metadata_not_indexed", "message": "Paper metadata was not indexed"},
        )

    summary = PaperInsightRepository(db).get_summaries_by_arxiv_ids(
        [stored.arxiv_id]
    ).get(stored.arxiv_id)
    response = PaperResponse.model_validate(stored).model_copy(
        update={"insight_summary": summary}
    )
    return PaperIngestResponse(status="ingested", **response.model_dump())


@router.post(
    "/match-project",
    response_model=ProjectMatchResponse,
    dependencies=[Depends(get_current_user), Depends(rate_limit("browse"))],
)
def match_project_to_papers(
    request: ProjectMatchRequest,
    opensearch: OpenSearchDep,
    db: SessionDep,
    user: OptionalUserDep = None,
) -> ProjectMatchResponse:
    """Rank papers from the vector-free metadata index for a project description."""
    try:
        result = ProjectPaperMatchService(opensearch).match(request, preferences(db, user))
        states = vote_states(db, [p.arxiv_id for p in result.papers], user)
        result.papers = [p.model_copy(update=states.get(p.arxiv_id, {})) for p in result.papers]
        return result
    except ProjectMatchSearchUnavailableError as exc:
        # Don't expose internal OpenSearch details or fall back to global chunk search.
        raise HTTPException(
            status_code=503,
            detail="Project matching is temporarily unavailable because metadata search failed.",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Project matching is temporarily unavailable.") from exc


@router.post("/radar", response_model=ResearchRadarResponse, dependencies=[Depends(rate_limit("browse"))])
def research_radar(
    request: ResearchRadarRequest,
    opensearch: OpenSearchDep,
    db: SessionDep,
    user: OptionalUserDep = None,
) -> ResearchRadarResponse:
    """Return a recent, metadata-only feed for a bounded set of research topics."""
    try:
        result = ResearchRadarService(opensearch).search(request, preferences(db, user))
        states = vote_states(db, [p.arxiv_id for p in result.papers], user)
        result.papers = [p.model_copy(update=states.get(p.arxiv_id, {})) for p in result.papers]
        return result
    except ResearchRadarUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail="Research radar is temporarily unavailable because all metadata searches failed.",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Research radar is temporarily unavailable.") from exc


@router.post(
    "/{arxiv_id}/prepare",
    response_model=PaperPreparationResponse,
    dependencies=[Depends(get_current_user), Depends(rate_limit("paper"))],
)
async def prepare_paper(
    arxiv_id: str,
    db: SessionDep,
    arxiv: ArxivDep,
    pdf_parser: PDFParserDep,
    embeddings: EmbeddingsDep,
    opensearch: OpenSearchDep,
    settings: SettingsDep,
) -> PaperPreparationResponse:
    """Download/parse/index only the selected exact paper version, on demand."""
    chunker = TextChunker(
        chunk_size=settings.chunking.chunk_size,
        overlap_size=settings.chunking.overlap_size,
        min_chunk_size=settings.chunking.min_chunk_size,
    )
    indexer = HybridIndexingService(chunker, embeddings, opensearch)
    service = PaperPreparationService(
        PaperRepository(db), arxiv, pdf_parser, indexer, opensearch, settings=settings
    )
    try:
        return PaperPreparationResponse(**(await service.prepare(arxiv_id)))
    except PaperPreparationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Paper {arxiv_id!r} was not found") from exc
    except PaperPreparationDownloadError as exc:
        raise HTTPException(status_code=502, detail={"code": "pdf_download_failed", "message": str(exc)}) from exc
    except PaperPreparationParsingError as exc:
        raise HTTPException(status_code=422, detail={"code": "pdf_parsing_failed", "message": str(exc)}) from exc
    except PaperPreparationStorageError as exc:
        raise HTTPException(status_code=503, detail={"code": "parsed_content_not_saved", "message": str(exc)}) from exc
    except PaperPreparationIndexingError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "parsed_not_indexed",
                "message": str(exc),
                "parsed_content_saved": exc.parsed_saved,
                "retry": "Repeat this request to retry indexing saved parsed content; PDF parsing will be skipped.",
                "indexing_stats": exc.stats,
            },
        ) from exc


@router.get("/{arxiv_id}/deep-dive", response_model=PaperDeepDiveResponse, dependencies=[Depends(get_current_user)])
def cached_deep_dive(arxiv_id: str, db: SessionDep):
    brief = PaperDeepDiveService.restore(PaperBriefRepository(db), arxiv_id)
    if brief is None:
        raise HTTPException(404, "No cached Deep Dive")
    return brief


@router.post(
    "/{arxiv_id}/deep-dive",
    response_model=PaperDeepDiveResponse,
    dependencies=[Depends(get_current_user), Depends(rate_limit("paper"))],
)
async def paper_deep_dive(
    arxiv_id: str,
    request: PaperDeepDiveRequest,
    http_request: Request,
    user: CurrentUserDep,
    db: SessionDep,
    opensearch: OpenSearchDep,
    embeddings: EmbeddingsDep,
    ollama: OllamaDep,
    settings: SettingsDep,
) -> PaperDeepDiveResponse:
    """Generate/reuse a validated brief from this paper's retrieved full-text chunks only."""
    repository = PaperBriefRepository(db)
    # Serialize concurrent generation for the same exact paper across API workers.
    await asyncio.to_thread(repository.lock_generation, arxiv_id)
    cached = PaperDeepDiveService.restore(repository, arxiv_id)
    if cached is not None:
        return cached
    debit = await asyncio.to_thread(credit_on_success, http_request, user)
    service = PaperDeepDiveService(
        paper_repository=PaperRepository(db),
        brief_repository=repository,
        opensearch_client=opensearch,
        embeddings_service=embeddings,
        ollama_client=ollama,
        settings=settings,
    )
    try:
        result = await service.generate(arxiv_id, request)
        if not result.cached:
            await asyncio.to_thread(debit)
        return result
    except PaperDeepDiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Paper {arxiv_id!r} was not found") from exc
    except PaperDeepDiveNotPreparedError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "paper_not_prepared", "message": "Prepare this paper's full text before requesting a Deep Dive."},
        ) from exc
    except PaperDeepDiveInsufficientEvidenceError as exc:
        raise HTTPException(status_code=422, detail={"code": "insufficient_evidence", "message": str(exc)}) from exc
    except PaperDeepDiveGenerationTimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail={"code": "generation_timeout", "message": str(exc)},
        ) from exc
    except PaperDeepDiveSearchUnavailableError as exc:
        raise HTTPException(status_code=503, detail={"code": "paper_search_unavailable", "message": str(exc)}) from exc
    except PaperDeepDiveGenerationUnavailableError as exc:
        raise HTTPException(status_code=503, detail={"code": "generation_unavailable", "message": str(exc)}) from exc
    except PaperDeepDivePersistenceError as exc:
        raise HTTPException(status_code=503, detail={"code": "brief_persistence_unavailable", "message": str(exc)}) from exc


@router.post("/{arxiv_id}/ask", response_model=PaperAskResponse, dependencies=[Depends(get_current_user), Depends(rate_limit("llm")), Depends(consume_user_credit, scope="function")])
async def ask_about_paper(
    request: PaperAskRequest,
    arxiv_id: str,
    db: SessionDep,
    opensearch: OpenSearchDep,
    embeddings: EmbeddingsDep,
    ollama: OllamaDep,
    langfuse: LangfuseDep,
    cache: CacheDep,
) -> PaperAskResponse:
    """Answer using evidence retrieved only from the exact selected paper ID."""
    try:
        service = PaperScopedRAGService(
            paper_repository=PaperRepository(db),
            opensearch_client=opensearch,
            embeddings_service=embeddings,
            ollama_client=ollama,
            rag_tracer=RAGTracer(langfuse),
            cache_client=cache,
        )
        return await service.ask(arxiv_id, request)
    except PaperNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"Paper {arxiv_id!r} was not found") from exc
    except PaperNotIndexedError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "full_text_not_indexed",
                "message": "This paper exists as metadata, but its full text is not indexed. Full-text processing is required.",
            },
        ) from exc
    except (PaperSearchUnavailableError, PaperGenerationUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Paper question-answering service is unavailable") from exc


@router.get("/{arxiv_id}/upvote")
def get_paper_vote(arxiv_id: str, db: SessionDep, user: OptionalUserDep = None):
    state = vote_states(db, [arxiv_id], user).get(arxiv_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    return state


@router.post("/{arxiv_id}/upvote")
def toggle_paper_vote(arxiv_id: str, db: SessionDep, user: CurrentUserDep, upvoted: bool | None = None):
    result = change_vote(db, arxiv_id, user.user_id, upvoted)
    if result is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    return result


@router.get("/{arxiv_id}", response_model=PaperResponse)
def get_paper_details(
    db : SessionDep,
    user: OptionalUserDep = None,
    arxiv_id: str = Path(
        ..., description="The arXiv ID of the paper to retrieve details for", examples=["2101.00001"]
    )
) -> PaperResponse: 
    """Get details of paper by arXiv ID."""
    paper_repo = PaperRepository(db)
    paper = paper_repo.get_by_arxiv_id(arxiv_id)
    if paper is None and re.fullmatch(r"\d{4}\.\d{4,5}", arxiv_id):
        paper = paper_repo.get_by_arxiv_id_family(arxiv_id)
    if not paper: 
        raise HTTPException(status_code=404, detail=f"Paper with arXiv ID {arxiv_id} not found.")
    return PaperResponse.model_validate(paper).model_copy(update=vote_states(db, [paper.arxiv_id], user)[paper.arxiv_id])
