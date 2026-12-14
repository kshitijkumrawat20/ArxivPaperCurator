import asyncio
import logging
import math
import random
import time
from typing import Any, Dict, List

import httpx
from src.schema.embeddings.jina import JinaEmbeddingRequest, JinaEmbeddingResponse

logger = logging.getLogger(__name__)
RETRYABLE_STATUSES = {429, 502, 503, 504}
RETRY_BACKOFF_SECONDS = (3.0, 6.0, 12.0, 24.0)
MAX_PASSAGE_BATCH_SIZE = 32
MAX_INPUT_CHARS = 24000


def _sanitize_input(text: str) -> str:
    """Keep inputs non-empty and below Jina's per-input token limit."""
    sanitized = text if isinstance(text, str) else str(text)
    if not sanitized.strip():
        return " "
    return sanitized[:MAX_INPUT_CHARS]


class JinaEmbeddingsClient:
    """Client for Jina AI embeddings API.

    Uses Jina embeddings v3 model with 1024 dimensions optimized for retrieval.
    Documentation: https://jina.ai/embeddings
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.jina.ai/v1",
        min_interval_seconds: float = 1.5,
    ):
        """Initialize Jina embeddings client.

        :param api_key: Jina API key
        :param base_url: API base URL
        """
        self.api_key = api_key
        self.base_url = base_url
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        self.client = httpx.AsyncClient(timeout=30.0)
        if not math.isfinite(min_interval_seconds) or min_interval_seconds < 0:
            raise ValueError("min_interval_seconds must be a finite non-negative value")
        self.min_interval_seconds = min_interval_seconds
        self._request_lock = asyncio.Lock()
        self._last_request_at: float | None = None
        logger.info("Jina embeddings client initialized")

    async def embed_passages(self, texts: List[str], batch_size: int = 100) -> List[List[float]]:
        """Embed text passages for indexing.

        :param texts: List of text passages to embed
        :param batch_size: Number of texts to process in each API call
        :returns: List of embedding vectors
        """
        if batch_size < 1:
            raise ValueError("batch_size must be greater than zero")

        embeddings = []
        effective_batch_size = min(batch_size, MAX_PASSAGE_BATCH_SIZE)

        for i in range(0, len(texts), effective_batch_size):
            batch = [_sanitize_input(text) for text in texts[i : i + effective_batch_size]]
            request_data = JinaEmbeddingRequest(
                model="jina-embeddings-v3", task="retrieval.passage", dimensions=1024, input=batch
            )

            try:
                response = await self._post_with_retry(
                    json=request_data.model_dump()
                )
                response.raise_for_status()

                result = JinaEmbeddingResponse(**response.json())
                batch_embeddings = [item["embedding"] for item in result.data]
                embeddings.extend(batch_embeddings)

                logger.debug(f"Embedded batch of {len(batch)} passages")

            except httpx.HTTPError as e:
                logger.error(f"Error embedding passages: {e}")
                raise
            except Exception as e:
                logger.error(f"Unexpected error in embed_passages: {e}")
                raise

        logger.info(f"Successfully embedded {len(texts)} passages")
        return embeddings

    async def embed_query(self, query: str) -> List[float]:
        """Embed a search query.

        :param query: Query text to embed
        :returns: Embedding vector for the query
        """
        request_data = JinaEmbeddingRequest(
            model="jina-embeddings-v3",
            task="retrieval.query",
            dimensions=1024,
            input=[_sanitize_input(query)],
        )

        try:
            response = await self._post_with_retry(json=request_data.model_dump())
            response.raise_for_status()

            result = JinaEmbeddingResponse(**response.json())
            embedding = result.data[0]["embedding"]

            logger.debug(f"Embedded query: '{query[:50]}...'")
            return embedding

        except httpx.HTTPError as e:
            logger.error(f"Error embedding query: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in embed_query: {e}")
            raise

    async def _post_with_retry(self, *, json: Dict[str, Any]) -> httpx.Response:
        """Pace Jina requests and retry rate-limited or transient server responses."""
        for attempt in range(len(RETRY_BACKOFF_SECONDS) + 1):
            async with self._request_lock:
                now = time.monotonic()
                if self._last_request_at is not None:
                    elapsed = now - self._last_request_at
                    delay = self.min_interval_seconds - elapsed
                    if delay > 0:
                        await asyncio.sleep(delay)
                self._last_request_at = time.monotonic()
                response = await self.client.post(
                    f"{self.base_url}/embeddings",
                    headers=self.headers,
                    json=json,
                )

            if response.status_code not in RETRYABLE_STATUSES:
                return response
            if attempt == len(RETRY_BACKOFF_SECONDS):
                response.raise_for_status()

            retry_after = response.headers.get("Retry-After")
            try:
                retry_after_seconds = float(retry_after) if retry_after is not None else None
                retry_delay = (
                    min(max(retry_after_seconds, 0.0), 30.0)
                    if retry_after_seconds is not None and math.isfinite(retry_after_seconds)
                    else None
                )
            except (TypeError, ValueError):
                retry_delay = None

            if retry_delay is None:
                base_delay = RETRY_BACKOFF_SECONDS[attempt]
                retry_delay = random.uniform(base_delay * 0.9, base_delay * 1.1)

            logger.warning(
                "Jina returned HTTP %s; retrying request %s/4 after %.2f seconds",
                response.status_code,
                attempt + 1,
                retry_delay,
            )
            await asyncio.sleep(retry_delay)

        raise RuntimeError("Jina request retry loop exited unexpectedly")

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()

    async def __aenter__(self):
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.close()
