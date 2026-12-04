import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from src.config import RateLimitSettings, Settings
from src.middleware import RedisRateLimiter, rate_limit


def test_local_sliding_window_limits_requests_and_is_bucket_scoped():
    limiter = RedisRateLimiter(None, RateLimitSettings(window_seconds=60))

    assert limiter.check("192.0.2.1", "paper", 1) == (True, 0)
    allowed, retry_after = limiter.check("192.0.2.1", "paper", 1)
    assert allowed is False
    assert retry_after > 0
    assert limiter.check("192.0.2.1", "llm", 1) == (True, 0)


def test_redis_failure_falls_back_to_local_window():
    redis_client = Mock()
    redis_client.eval.side_effect = ConnectionError("Redis unavailable")
    limiter = RedisRateLimiter(redis_client, RateLimitSettings(window_seconds=60))

    assert limiter.check("192.0.2.2", "llm", 1) == (True, 0)
    allowed, retry_after = limiter.check("192.0.2.2", "llm", 1)
    assert allowed is False
    assert retry_after > 0


def test_redis_backend_uses_atomic_sliding_window_script():
    redis_client = Mock()
    redis_client.eval.return_value = [0, 1200]
    limiter = RedisRateLimiter(redis_client, RateLimitSettings(window_seconds=60))

    assert limiter.check("192.0.2.3", "paper", 15) == (False, 2)
    args = redis_client.eval.call_args.args
    assert "ZREMRANGEBYSCORE" in args[0]
    assert args[1] == 1
    assert args[2].startswith("rate-limit:paper:")
    assert args[4:6] == (60000, 15)


def test_rate_limit_dependency_returns_retry_after_header():
    settings = Settings(
        rate_limit=RateLimitSettings(
            window_seconds=60,
            paper_max_requests=1,
            redis_timeout_seconds=1,
        )
    )
    app = SimpleNamespace(state=SimpleNamespace(settings=settings, rate_limiter=RedisRateLimiter(None, settings.rate_limit)))
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/papers/2501.00001/prepare",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("192.0.2.4", 1234),
            "http_version": "1.1",
            "app": app,
        }
    )
    dependency = rate_limit("paper")

    async def check_limit():
        await dependency(request)
        await dependency(request)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(check_limit())

    assert exc_info.value.status_code == 429
    assert exc_info.value.headers["Retry-After"].isdigit()
    assert exc_info.value.detail["code"] == "rate_limit_exceeded"
