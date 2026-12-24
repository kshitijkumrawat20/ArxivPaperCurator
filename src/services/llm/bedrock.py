"""Bedrock Runtime Converse / ConverseStream through the LangChain AWS adapter."""
import json
from functools import lru_cache

from botocore.config import Config
from langchain_aws import ChatBedrockConverse

from src.services.llm.chat import ChatClient
from src.services.llm.throttle import LimitedModel
from src.services.ollama.prompts import RAGPromptBuilder


class BedrockClient(ChatClient):
    def __init__(self, settings):
        self.default_model = settings.selected_llm_model
        self.insight_model = settings.insight_model
        self.prompt_builder = RAGPromptBuilder()

    @lru_cache(maxsize=8)
    def _model(self, model, temperature):
        return LimitedModel(ChatBedrockConverse(
            model=model, temperature=temperature, max_tokens=4096,
            config=Config(connect_timeout=5, read_timeout=60, retries={"total_max_attempts": 1}),
        ))

    def get_langchain_model(self, model=None, temperature=0.0, **kwargs):
        return self._model(self.insight_model if model == self.insight_model else self.default_model, temperature)

    @staticmethod
    def schema_options(schema):
        return {}

    async def generate(self, model, prompt, stream=False, **kwargs):
        schema = kwargs.get("format")
        if isinstance(schema, dict):
            specification = json.dumps(schema, ensure_ascii=False)
            if specification not in prompt:
                prompt += "\nJSON schema:\n" + specification
            prompt += "\nReturn only one JSON object, without Markdown fences."
        return await super().generate(model, prompt, stream=stream, **kwargs)

    async def health_check(self):
        return {"status": "healthy", "message": "Bedrock configured. Model access is checked during generation."}
