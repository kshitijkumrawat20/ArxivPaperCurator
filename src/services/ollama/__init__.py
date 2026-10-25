"""Ollama provider exports (loaded lazily to keep provider selection optional)."""

__all__ = ["OllamaClient"]


def __getattr__(name):
    if name == "OllamaClient":
        from .client import OllamaClient
        return OllamaClient
    raise AttributeError(name)
