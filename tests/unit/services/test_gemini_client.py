from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from src.exception import LLMException
from src.services.gemini.client import GeminiClient


def client(api_key="test-key"):
    return GeminiClient(SimpleNamespace(
        gemini_api_key=api_key,
        llm_model="gemini-2.5-flash",
        ollama_timeout=30,
    ))


@pytest.mark.asyncio
async def test_generate_invokes_selected_gemini_model():
    instance = client()
    fake_model = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(
        content="Grounded response",
        usage_metadata={"input_tokens": 12, "output_tokens": 5, "total_tokens": 17},
    )))
    with patch.object(instance, "get_langchain_model", return_value=fake_model) as model_factory:
        result = await instance.generate("gemini-test", "Prompt", temperature=0.2)

    model_factory.assert_called_once_with("gemini-test", temperature=0.2)
    fake_model.ainvoke.assert_awaited_once_with("Prompt")
    assert result["response"] == "Grounded response"
    assert result["usage_metadata"]["total_tokens"] == 17


def test_gemini_requires_api_key():
    with pytest.raises(LLMException, match="GEMINI_API_KEY"):
        client("").get_langchain_model()


@pytest.mark.asyncio
async def test_generate_maps_json_schema_to_gemini_structured_output():
    instance = client()
    schema = {"type": "object", "properties": {"summary": {"type": "string"}}}
    fake_model = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(
        content='{"summary":"Evidence-based"}', usage_metadata={},
    )))
    with patch.object(instance, "get_langchain_model", return_value=fake_model) as model_factory:
        await instance.generate(None, "Return JSON", format=schema)

    model_factory.assert_called_once_with(
        None,
        temperature=0.0,
        response_mime_type="application/json",
        response_schema=schema,
    )


@pytest.mark.asyncio
async def test_generate_stream_normalizes_string_and_structured_content():
    instance = client()

    async def stream(_prompt):
        yield SimpleNamespace(content="Plain ")
        yield SimpleNamespace(content=[{"type": "text", "text": "structured"}, {"text": " block"}])

    fake_model = SimpleNamespace(astream=stream)
    with patch.object(instance, "get_langchain_model", return_value=fake_model):
        chunks = [
            chunk async for chunk in instance.generate_stream(model=None, prompt="Prompt")
        ]

    assert [chunk["response"] for chunk in chunks] == ["Plain ", "structured block", ""]
    assert chunks[-1]["done"] is True
