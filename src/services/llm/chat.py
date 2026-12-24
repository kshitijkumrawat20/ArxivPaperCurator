"""Chat model implementation of the application's LLM client interface."""

import logging
from typing import Any, Dict, List, Optional

from src.exception import LLMException
from src.schema.ollama import RAGResponse
from src.services.streaming import streamed_content_to_text

logger = logging.getLogger(__name__)


class ChatClient:
    async def generate(
        self, model: Optional[str], prompt: str, stream: bool = False, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        if stream:
            raise LLMException("Use generate_stream() for LLM streaming responses")
        try:
            temperature = kwargs.pop("temperature", 0.0)
            response_format = kwargs.pop("format", None)
            model_kwargs = {}
            if isinstance(response_format, dict):
                model_kwargs = self.schema_options(response_format)
            llm = self.get_langchain_model(model, temperature=temperature, **model_kwargs)
            response = await llm.ainvoke(prompt)
            usage = getattr(response, "usage_metadata", None) or {}
            content = response.content
            if isinstance(content, list):
                content = "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
            if not isinstance(content, str) or not content.strip():
                raise LLMException("Generation returned no text")
            return {
                "response": content,
                "usage_metadata": {
                    "prompt_tokens": usage.get("input_tokens", 0),
                    "completion_tokens": usage.get("output_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                },
            }
        except LLMException:
            raise
        except Exception as exc:
            raise LLMException(f"LLM generation failed: {exc}") from exc

    async def generate_stream(self, model: Optional[str], prompt: str, **kwargs: Any):
        try:
            llm = self.get_langchain_model(model, temperature=kwargs.pop("temperature", 0.0))
            has_text = False
            async for chunk in llm.astream(prompt):
                content = streamed_content_to_text(chunk.content)
                if content:
                    has_text = True
                    yield {"response": content, "done": False}
            if not has_text:
                raise LLMException("Generation returned an empty stream")
            yield {"response": "", "done": True}
        except Exception as exc:
            raise LLMException(f"LLM streaming generation failed: {exc}") from exc

    async def generate_rag_answer(
        self,
        query: str,
        chunks: List[Dict[str, Any]],
        model: Optional[str] = None,
        use_structured_output: bool = False,
        paper_scope: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            if use_structured_output:
                prompt_data = self.prompt_builder.create_structured_prompt(query, chunks, paper_scope=paper_scope)
                llm = self.get_langchain_model(model, temperature=0.7).with_structured_output(RAGResponse)
                result = await llm.ainvoke(prompt_data["prompt"])
                validated = RAGResponse.model_validate(result)
                if not validated.answer.strip():
                    raise LLMException("Generation returned an empty answer")
                return validated.model_dump()

            prompt = self.prompt_builder.create_rag_prompt(query, chunks, paper_scope=paper_scope)
            generated = await self.generate(model=model, prompt=prompt, temperature=0.7)
            answer = generated["response"]
            sources = []
            seen = set()
            for chunk in chunks:
                arxiv_id = chunk.get("arxiv_id")
                if arxiv_id:
                    clean_id = arxiv_id.split("v")[0] if "v" in arxiv_id else arxiv_id
                    url = f"https://arxiv.org/pdf/{clean_id}.pdf"
                    if url not in seen:
                        sources.append(url)
                        seen.add(url)
            return {
                "answer": answer,
                "sources": sources,
                "confidence": "medium",
                "citations": list(dict.fromkeys(c.get("arxiv_id") for c in chunks if c.get("arxiv_id")))[:5],
            }
        except LLMException:
            raise
        except Exception as exc:
            logger.exception("Error generating LLM RAG answer")
            raise LLMException(f"Failed to generate LLM RAG answer: {exc}") from exc

    async def generate_rag_answer_stream(self, query: str, chunks: List[Dict[str, Any]], model: Optional[str] = None):
        prompt = self.prompt_builder.create_rag_prompt(query, chunks)
        async for chunk in self.generate_stream(model=model, prompt=prompt, temperature=0.7):
            yield chunk

