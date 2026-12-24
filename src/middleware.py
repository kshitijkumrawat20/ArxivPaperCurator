"""Request logging and rate limiting for cost-intensive API operations."""

import asyncio
import hashlib
import logging
import math
import time
import uuid
from collections import deque
from threading import Lock

from fastapi import HTTPException, Request

from src.config import RateLimitSettings, get_settings

logger = logging.getLogger(__name__)

_SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    return {0, math.max(1, tonumber(oldest[2]) + window - now)}
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return {1, 0}
"""


def log_request(method: str, path: str) -> None:
    """Simple request logging."""
    logger.info(f"{method} {path}")


def log_error(error: str, method: str, path: str) -> None:
    """Simple error logging."""
    logger.error(f"Error in {method} {path}: {error}")


class RedisRateLimiter:
    """Atomic Redis sliding window with a per-process fallback."""

    def __init__(self, redis_client, settings: RateLimitSettings):
        self.redis_client = redis_client
        self.settings = settings
        self._local_windows: dict[str, deque[float]] = {}
        self._local_lock = Lock()

    @staticmethod
    def _key(client_ip: str, bucket: str) -> str:
        ip_digest = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()
        return f"rate-limit:{bucket}:{ip_digest}"

    def check(self, client_ip: str, bucket: str, limit: int) -> tuple[bool, int]:
        """Return whether a request is allowed and the retry delay in seconds."""
        key = self._key(client_ip, bucket)
        if self.redis_client is not None:
            now_ms = int(time.time() * 1000)
            window_ms = self.settings.window_seconds * 1000
            try:
                result = self.redis_client.eval(
                    _SLIDING_WINDOW_SCRIPT,
                    1,
                    key,
                    now_ms,
                    window_ms,
                    limit,
                    f"{now_ms}:{uuid.uuid4().hex}",
                )
                allowed, retry_ms = int(result[0]), int(result[1])
                if allowed == 1:
                    return self.check_local(client_ip, bucket, limit)
                return False, max(1, math.ceil(retry_ms / 1000))
            except Exception as exc:
                logger.warning(
                    "Redis rate-limit check failed; using process-local fallback (%s)",
                    type(exc).__name__,
                )
        return self.check_local(client_ip, bucket, limit)

    def check_local(self, client_ip: str, bucket: str, limit: int) -> tuple[bool, int]:
        """Apply the same sliding window locally when Redis is unavailable."""
        key = self._key(client_ip, bucket)
        now = time.monotonic()
        cutoff = now - self.settings.window_seconds
        with self._local_lock:
            events = self._local_windows.setdefault(key, deque())
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = math.ceil(events[0] + self.settings.window_seconds - now)
                return False, max(1, retry_after)
            events.append(now)
            return True, 0


def rate_limit(bucket: str):
    """Create a FastAPI dependency enforcing the selected configured limit."""

    async def enforce_rate_limit(request: Request) -> None:
        settings = getattr(request.app.state, "settings", None) or get_settings()
        limit_settings = settings.rate_limit
        if not limit_settings.enabled:
            return

        limiter = getattr(request.app.state, "rate_limiter", None)
        if limiter is None:
            limiter = RedisRateLimiter(None, limit_settings)
            request.app.state.rate_limiter = limiter

        limit = (
            limit_settings.browse_max_requests if bucket == "browse" else limit_settings.paper_max_requests
            if bucket == "paper"
            else limit_settings.llm_max_requests
        )
        client_ip = request.client.host if request.client else "unknown"
        try:
            allowed, retry_after = await asyncio.wait_for(
                asyncio.to_thread(limiter.check, client_ip, bucket, limit),
                timeout=limit_settings.redis_timeout_seconds,
            )
        except asyncio.TimeoutError:
            logger.warning("Rate-limit check exceeded its timeout; using process-local fallback")
            allowed, retry_after = limiter.check_local(client_ip, bucket, limit)

        if not allowed:
            raise HTTPException(
                status_code=429,
                detail={
                    "code": "rate_limit_exceeded",
                    "message": "Too many requests. Please retry after the indicated delay.",
                },
                headers={"Retry-After": str(max(1, retry_after))},
            )

    return enforce_rate_limit
