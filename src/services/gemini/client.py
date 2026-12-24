"""Gemini-backed implementation of the application's LLM client interface."""

from typing import Any, Dict, Optional

from src.config import Settings
from src.exception import LLMException
from src.services.ollama.prompts import RAGPromptBuilder
from src.services.llm.chat import ChatClient
from src.services.llm.throttle import LimitedModel


class GeminiClient(ChatClient):
    @staticmethod
    def schema_options(schema):
        return {"response_mime_type": "application/json", "response_schema": schema}

    def __init__(self, settings: Settings):
        self.api_key = settings.gemini_api_key
        self.default_model = settings.llm_model
        self.timeout = settings.ollama_timeout
        self.prompt_builder = RAGPromptBuilder()

    def get_langchain_model(self, model: Optional[str] = None, temperature: float = 0.0, **model_kwargs: Any):
        if not self.api_key:
            raise LLMException("GEMINI_API_KEY is required for the configured Gemini provider")
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:
            raise LLMException("Install the declared langchain-google-genai dependency to use Gemini") from exc
        return LimitedModel(ChatGoogleGenerativeAI(max_retries=0,
            model=model or self.default_model,
            api_key=self.api_key,
            temperature=temperature,
            timeout=self.timeout,
            **model_kwargs,
        ))

    async def health_check(self) -> Dict[str, str]:
        if not self.api_key:
            raise LLMException("GEMINI_API_KEY is not configured")
        return {"status": "healthy", "message": "Gemini is configured; API connectivity is not probed by health checks"}

