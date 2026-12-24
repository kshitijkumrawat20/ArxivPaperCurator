"""Bound provider traffic per process, including LangGraph structured calls."""
import asyncio
import logging
import random

import httpx
import time
from contextlib import asynccontextmanager
from threading import BoundedSemaphore

from src.exception import LLMException

logger = logging.getLogger(__name__)
_SLOTS = BoundedSemaphore(3)


@asynccontextmanager
async def slot():
    deadline = time.monotonic() + 5
    while not _SLOTS.acquire(blocking=False):
        if time.monotonic() >= deadline:
            raise LLMException("Generation capacity is busy. Please retry shortly.")
        await asyncio.sleep(0.1)
    try:
        yield
    finally:
        _SLOTS.release()


def retryable(exc):
    if exc.__cause__ and retryable(exc.__cause__):
        return True
    response = getattr(exc, "response", {}) or {}
    code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
    status = getattr(exc, "code", None) or getattr(response, "status_code", None)
    if isinstance(response, dict):
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode", status)
    return (code in {"ThrottlingException", "ServiceUnavailableException", "InternalServerException", "ModelTimeoutException"}
            or status in (429, 500, 502, 503, 504) or isinstance(exc, (TimeoutError, httpx.TimeoutException))
            or type(exc).__name__ in {"ReadTimeoutError", "ConnectTimeoutError", "ResourceExhausted", "DeadlineExceeded"})


async def backoff(attempt, exc):
    delay = random.uniform(1, 2) * 2**attempt
    logger.warning("Generation attempt %d failed (%s), retrying in %.1fs", attempt + 1, type(exc).__name__, delay)
    await asyncio.sleep(delay)


class LimitedModel:
    def __init__(self, model):
        self.model = model

    def with_structured_output(self, *args, **kwargs):
        return LimitedModel(self.model.with_structured_output(*args, **kwargs))

    async def ainvoke(self, *args, **kwargs):
        async with slot():
            for attempt in range(3):
                try:
                    return await self.model.ainvoke(*args, **kwargs)
                except Exception as exc:
                    if attempt == 2 or not retryable(exc):
                        raise
                    await backoff(attempt, exc)

    async def astream(self, *args, **kwargs):
        async with slot():
            emitted = False
            for attempt in range(3):
                try:
                    async for chunk in self.model.astream(*args, **kwargs):
                        emitted = True
                        yield chunk
                    return
                except Exception as exc:
                    if emitted or attempt == 2 or not retryable(exc):
                        raise
                    await backoff(attempt, exc)
