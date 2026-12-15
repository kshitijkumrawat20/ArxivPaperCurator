from typing import Optional 
from src.config import Settings, get_settings
from .jina_client import JinaEmbeddingsClient

def make_embeddings_service(settings: Optional[Settings] = None) -> JinaEmbeddingsClient: 
    """Factory function to create embeddings service

    Creates a new client instance each time to avoid closed client issues.
    : param settings: Optional Settings instance
    : returns : JinaEmebeddingsClient instance 
    """

    if settings is None: 
        settings = get_settings()

    # Get API key from settings 
    api_key = settings.jina_api_key

    return JinaEmbeddingsClient(
        api_key=api_key,
        fallback_embed_url=settings.JINA_FALLBACK_EMBED_URL,
        fallback_api_key=settings.JINA_FALLBACK_API_KEY or settings.DOCLING_API_KEY,
        fallback_timeout_seconds=settings.JINA_FALLBACK_TIMEOUT_SECONDS,
    )
    
def make_embeddings_client(settings: Optional[Settings] = None) -> JinaEmbeddingsClient:
    """Factory function to create embeddings client

    Creates a new client instance each time to avoid closed client issues.
    : param settings: Optional Settings instance
    : returns : JinaEmebeddingsClient instance 
    """

    if settings is None: 
        settings = get_settings()

    # Get API key from settings 
    api_key = settings.jina_api_key

    return JinaEmbeddingsClient(
        api_key=api_key,
        fallback_embed_url=settings.JINA_FALLBACK_EMBED_URL,
        fallback_api_key=settings.JINA_FALLBACK_API_KEY or settings.DOCLING_API_KEY,
        fallback_timeout_seconds=settings.JINA_FALLBACK_TIMEOUT_SECONDS,
    )