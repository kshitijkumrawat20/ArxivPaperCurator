from types import SimpleNamespace
from unittest.mock import patch

from src.services.llm.factory import make_llm_client


def test_provider_factory_selects_gemini_by_default_setting():
    settings = SimpleNamespace(llm_provider="gemini")
    with patch("src.services.llm.factory.get_settings", return_value=settings), \
         patch("src.services.llm.factory.GeminiClient") as gemini, \
         patch("src.services.llm.factory._make_ollama_client") as ollama:
        make_llm_client.cache_clear()
        make_llm_client()

    gemini.assert_called_once_with(settings)
    ollama.assert_not_called()
    make_llm_client.cache_clear()


def test_provider_factory_preserves_ollama_option():
    settings = SimpleNamespace(llm_provider="ollama")
    with patch("src.services.llm.factory.get_settings", return_value=settings), \
         patch("src.services.llm.factory.GeminiClient") as gemini, \
         patch("src.services.llm.factory._make_ollama_client") as ollama:
        make_llm_client.cache_clear()
        make_llm_client()

    ollama.assert_called_once_with(settings)
    gemini.assert_not_called()
    make_llm_client.cache_clear()
