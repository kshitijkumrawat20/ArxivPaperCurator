"""Production-safe, env-gated Sentry instrumentation for FastAPI."""

from typing import Any

import sentry_sdk
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.config import Settings

IGNORED_TRACE_PATHS = frozenset({"/health", "/api/v1/health"})
IGNORED_HTTP_STATUS_CODES = frozenset({400, 401, 403, 404, 422, 429})
SENSITIVE_HEADERS = frozenset(
    {
        "authorization",
        "cookie",
        "set-cookie",
        "webhook-signature",
        "x-api-key",
        "x-clerk-auth-token",
        "proxy-authorization",
    }
)
SENSITIVE_ENV_VARS = frozenset(
    {
        "HTTP_AUTHORIZATION",
        "HTTP_COOKIE",
        "HTTP_WEBHOOK_SIGNATURE",
        "HTTP_X_API_KEY",
    }
)


def make_traces_sampler(default_sample_rate: float):
    """Return a Sentry traces_sampler that drops health probes and CORS preflights."""

    def traces_sampler(sampling_context: dict[str, Any]) -> float:
        asgi_scope = sampling_context.get("asgi_scope") or {}
        method = str(asgi_scope.get("method") or "").upper()
        path = str(asgi_scope.get("path") or "")
        if not path:
            tx_name = str((sampling_context.get("transaction_context") or {}).get("name") or "")
            path = tx_name.split(" ", 1)[-1] if " " in tx_name else tx_name
        normalized_path = path.rstrip("/") or "/"
        if method == "OPTIONS" or normalized_path in IGNORED_TRACE_PATHS:
            return 0.0
        return float(default_sample_rate)

    return traces_sampler


def _is_expected_client_error(hint: dict[str, Any] | None) -> bool:
    if not hint or "exc_info" not in hint:
        return False
    exc_info = hint["exc_info"]
    if not isinstance(exc_info, tuple) or len(exc_info) < 2:
        return False
    exc = exc_info[1]
    if isinstance(exc, (RequestValidationError, ValidationError)):
        return True
    if isinstance(exc, StarletteHTTPException):
        return exc.status_code in IGNORED_HTTP_STATUS_CODES
    return False


def _scrub_headers(headers: Any) -> Any:
    if isinstance(headers, dict):
        return {
            key: value
            for key, value in headers.items()
            if str(key).lower() not in SENSITIVE_HEADERS
        }
    if isinstance(headers, list):
        return [
            item
            for item in headers
            if not (
                isinstance(item, (list, tuple))
                and len(item) >= 1
                and str(item[0]).lower() in SENSITIVE_HEADERS
            )
        ]
    return headers


def scrub_sentry_event(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Drop expected 4xx noise and scrub credentials/PII before sending to Sentry."""
    if _is_expected_client_error(hint):
        return None

    request = event.get("request")
    if isinstance(request, dict):
        if "headers" in request:
            request["headers"] = _scrub_headers(request["headers"])
        request.pop("cookies", None)
        env = request.get("env")
        if isinstance(env, dict):
            for key in list(env):
                if str(key).upper() in SENSITIVE_ENV_VARS:
                    env.pop(key, None)

    user = event.get("user")
    if isinstance(user, dict):
        user_id = user.get("id")
        if user_id:
            event["user"] = {"id": str(user_id)}
        else:
            event.pop("user", None)

    return event


def init_sentry(settings: Settings) -> bool:
    """Initialize Sentry for FastAPI when SENTRY_DSN is configured; no-op otherwise."""
    dsn = (getattr(settings, "sentry_dsn", "") or "").strip()
    if not dsn:
        return False

    environment = getattr(settings, "sentry_environment", "production")
    sample_rate = float(getattr(settings, "sentry_traces_sample_rate", 0.1))

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        integrations=[
            StarletteIntegration(),
            FastApiIntegration(),
        ],
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "url_query_params": {"mode": "off"},
            "http_bodies": [],
            "gen_ai": {"inputs": False, "outputs": False},
        },
        traces_sampler=make_traces_sampler(sample_rate),
        before_send=scrub_sentry_event,
    )
    return True
