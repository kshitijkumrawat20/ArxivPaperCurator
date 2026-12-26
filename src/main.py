import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from src.config import get_cors_origins, get_settings
from src.db.factory import make_database
from src.observability.sentry import init_sentry
from src.routers import billing, hybrid_search, paper, ping, agentic_ask, user
from src.routers.ask import ask_router, stream_router
from src.services.arxiv.factory import make_arxiv_client
from src.services.embeddings.factory import make_embeddings_service
from src.services.opensearch.factory import make_opensearch_client
from src.services.llm.factory import make_llm_client
from src.services.pdf_parser.factory import make_pdf_parser_service
from src.services.cache.factory import make_cache_client 
from src.services.langfuse.factory import make_langfuse_tracer
from src.services.telegram.factory import make_telegram_service
from src.middleware import RedisRateLimiter


# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan for the API.
    """
    logger.info("Starting RAG API...")

    settings = get_settings()
    app.state.settings = settings

    database = make_database()
    app.state.database = database
    logger.info("Database connected")

    # Initialize search service
    opensearch_client = make_opensearch_client()
    app.state.opensearch_client = opensearch_client

    # Verify OpenSearch connectivity and create index if needed
    if opensearch_client.health_check():
        logger.info("OpenSearch connected successfully")

        # Setup hybrid index (supports all search types)
        setup_results = opensearch_client.setup_indices(force=False)
        if setup_results.get("hybrid_index"):
            logger.info("Hybrid index created")
        else:
            logger.info("Hybrid index already exists")

        # Get simple statistics
        try:
            stats = opensearch_client.client.count(index=opensearch_client.index_name)
            logger.info(f"OpenSearch ready: {stats['count']} documents indexed")
        except Exception:
            logger.info("OpenSearch index ready (stats unavailable)")
    else:
        logger.warning("OpenSearch connection failed - search features will be limited")

    # Initialize other services (kept for future endpoints and notebook demos)
    app.state.arxiv_client = make_arxiv_client()
    app.state.pdf_parser = make_pdf_parser_service()
    app.state.embeddings_service = make_embeddings_service()
    app.state.llm_client = make_llm_client()
    # Kept as an alias for older integrations still using the historical state name.
    app.state.ollama_client = app.state.llm_client
    app.state.langfuse_tracer = make_langfuse_tracer()
    try:
        app.state.cache_client = make_cache_client(settings)
    except Exception as exc:
        logger.warning(
            "Redis cache initialization failed; continuing with local rate limiting (%s)",
            type(exc).__name__,
        )
        app.state.cache_client = None
    app.state.rate_limiter = RedisRateLimiter(
        getattr(app.state.cache_client, "redis", None),
        settings.rate_limit,
    )
    logger.info("Services initialized: arXiv API client, PDF parser, OpenSearch, Embeddings, %s, langfuse, Cache", settings.llm_provider)
    telegram_service = make_telegram_service(
        opensearch_client = app.state.opensearch_client, 
        embeddings_client = app.state.embeddings_service, 
        ollama_client = app.state.llm_client,
        cache_client = app.state.cache_client, 
        langfuse_tracer = app.state.langfuse_tracer,
    )
    if telegram_service: 
        app.state.telegram_service = telegram_service
        try: 
            await telegram_service.start()
            logger.info("Telegram bot started successfully")
        except Exception as e:
            logger.error(f"Failed to start Telegram bot: {e}")
    else:
        logger.info("Telegram bot not configured - skipping Initialization")

    logger.info("API ready")
    yield

    # Cleanup
    if hasattr(app.state, "telegram_service") and app.state.telegram_service:
        await app.state.telegram_service.stop()
        logger.info("Telegram bot stopped")

    database.teardown()
    logger.info("API shutdown complete")


init_sentry(get_settings())

app = FastAPI(
    title="arXiv Paper Curator API",
    description="Personal arXiv CS.AI paper curator with RAG capabilities",
    version=os.getenv("APP_VERSION", "0.1.0"),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(get_settings().cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(ping.router, prefix="/api/v1")
app.include_router(ask_router, prefix="/api/v1") # RAG endpoint for question answering
app.include_router(stream_router, prefix="/api/v1") # streaming RAG endpoint for question answering
app.include_router(hybrid_search.router, prefix="/api/v1")  # Hybrid search supporting all modes
app.include_router(paper.router, prefix="/api/v1")  # Paper metadata list and detail endpoints
app.include_router(agentic_ask.router)  # Agentic RAG endpoint for question answering
app.include_router(user.router)
app.include_router(billing.router, prefix="/api/v1")


if __name__ == "__main__":
    uvicorn.run(app, port=8000, host="0.0.0.0")
