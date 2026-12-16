import asyncio
import logging
import math
import os
import random
import time
from typing import Any, Dict, List

import httpx
from src.schema.embeddings.jina import JinaEmbeddingRequest

logger = logging.getLogger(__name__)
RETRYABLE_STATUSES = {429, *range(500, 600)}
# Shared across client instances created by the factories; resets on process restart.
_cloud_quota_exhausted = False
_consecutive_exhausted_429 = 0


def _open_quota_circuit():
    global _cloud_quota_exhausted
    if not _cloud_quota_exhausted:
        _cloud_quota_exhausted = True
        logger.warning("Jina Cloud quota circuit opened; using HF Space embeddings until process restart")
RETRY_BACKOFF_SECONDS = (3.0, 6.0, 12.0, 24.0)
EMBED_SUB_BATCH_SIZE = 16
FALLBACK_RETRY_BACKOFF_SECONDS = (10.0, 20.0, 40.0)
FALLBACK_RETRYABLE_STATUSES = {429, 502, 503, 504}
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
        fallback_embed_url: str | None = None,
        fallback_api_key: str = "",
        fallback_timeout_seconds: float = 120.0,
    ):
        """Initialize Jina embeddings client.

        :param api_key: Jina API key
        :param base_url: API base URL
        """
        self.fallback_embed_url = (
            fallback_embed_url if fallback_embed_url is not None else
            os.getenv("JINA_FALLBACK_EMBED_URL") or "https://kshitijk20-reddit-hack.hf.space/embed"
        )
        self.fallback_api_key = (
            fallback_api_key
            or os.getenv("JINA_FALLBACK_API_KEY", "")
            or os.getenv("DOCLING_API_KEY", "")
        ).strip()
        self.fallback_timeout_seconds = fallback_timeout_seconds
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
        effective_batch_size = min(batch_size, EMBED_SUB_BATCH_SIZE)

        for i in range(0, len(texts), effective_batch_size):
            batch = [_sanitize_input(text) for text in texts[i : i + effective_batch_size]]
            request_data = JinaEmbeddingRequest(
                model="jina-embeddings-v3", task="retrieval.passage", dimensions=1024, input=batch
            )

            try:
                response = await self._post_with_retry(
                    json=request_data.model_dump(include={"model", "input", "task", "dimensions"})
                )
                response.raise_for_status()

                result = response.json()
                batch_embeddings = [item["embedding"] for item in result["data"]]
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
            response = await self._post_with_retry(json=request_data.model_dump(include={"model", "input", "task", "dimensions"}))
            response.raise_for_status()

            result = response.json()
            embedding = result["data"][0]["embedding"]

            logger.debug(f"Embedded query: '{query[:50]}...'")
            return embedding

        except httpx.HTTPError as e:
            logger.error(f"Error embedding query: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in embed_query: {e}")
            raise

    async def _post_fallback(self, *, json: Dict[str, Any]) -> httpx.Response:
        """Allow CPU inference and cold restarts up to four attempts per batch."""
        for attempt in range(len(FALLBACK_RETRY_BACKOFF_SECONDS) + 1):
            try:
                response = await self.client.post(
                    self.fallback_embed_url,
                    headers={"X-API-Key": self.fallback_api_key},
                    json=json,
                    timeout=self.fallback_timeout_seconds,
                )
                response.raise_for_status()
                return response
            except (httpx.HTTPStatusError, httpx.ReadTimeout, httpx.ConnectTimeout, httpx.RemoteProtocolError) as exc:
                if isinstance(exc, httpx.HTTPStatusError):
                    if exc.response.status_code not in FALLBACK_RETRYABLE_STATUSES:
                        raise
                    reason = f"HTTP {exc.response.status_code}"
                else:
                    reason = type(exc).__name__
                if attempt == len(FALLBACK_RETRY_BACKOFF_SECONDS):
                    raise
                delay = FALLBACK_RETRY_BACKOFF_SECONDS[attempt]
                logger.warning("HF Space /embed returned %s; retrying in %.0fs...", reason, delay)
                await asyncio.sleep(delay)

        raise RuntimeError("HF Space retry loop exited unexpectedly")

    async def _post_with_retry(self, *, json: Dict[str, Any]) -> httpx.Response:
        """Pace Jina requests and retry rate-limited or transient server responses."""
        global _consecutive_exhausted_429
        if not self.api_key.strip() or _cloud_quota_exhausted:
            return await self._post_fallback(json=json)
        for attempt in range(len(RETRY_BACKOFF_SECONDS) + 1):
            if _cloud_quota_exhausted:
                return await self._post_fallback(json=json)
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

            quota_error = response.is_error and any(
                word in response.text.lower() for word in ("quota", "balance", "insufficient tokens")
            )
            if response.status_code == 402 or quota_error:
                _open_quota_circuit()
                return await self._post_fallback(json=json)
            if response.status_code in {401, 403}:
                _consecutive_exhausted_429 = 0
                return await self._post_fallback(json=json)
            if response.status_code not in RETRYABLE_STATUSES:
                _consecutive_exhausted_429 = 0
                return response
            if attempt == len(RETRY_BACKOFF_SECONDS):
                if response.status_code == 429:
                    _consecutive_exhausted_429 += 1
                    if _consecutive_exhausted_429 >= 2:
                        _open_quota_circuit()
                else:
                    _consecutive_exhausted_429 = 0
                logger.warning("Jina Cloud retries exhausted (HTTP %s); using HF Space", response.status_code)
                return await self._post_fallback(json=json)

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
