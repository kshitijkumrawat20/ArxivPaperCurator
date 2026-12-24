"""Factory for the configured generation provider."""

from functools import lru_cache

from src.config import get_settings
from src.services.gemini.client import GeminiClient


def _make_ollama_client(settings):
    from src.services.ollama.client import OllamaClient
    return OllamaClient(settings)


@lru_cache(maxsize=1)
def make_llm_client():
    settings = get_settings()
    if settings.llm_provider == "bedrock":
        from src.services.llm.bedrock import BedrockClient
        return BedrockClient(settings)
    if settings.llm_provider == "gemini":
        return GeminiClient(settings)
    if settings.llm_provider == "ollama":
        return _make_ollama_client(settings)
    raise ValueError(f"Unknown generation provider: {settings.llm_provider}")
