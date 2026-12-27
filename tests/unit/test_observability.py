from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import sentry_sdk
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient

from src.main import app
from src.observability import sentry as sentry_observability


def test_app_boots_cleanly_with_empty_sentry_dsn(monkeypatch):
    init_mock = MagicMock()
    monkeypatch.setattr(sentry_observability.sentry_sdk, "init", init_mock)

    settings = SimpleNamespace(
        sentry_dsn="   ",
        sentry_environment="development",
        sentry_traces_sample_rate=0.1,
    )
    assert sentry_observability.init_sentry(settings) is False
    init_mock.assert_not_called()

    llm_mock = MagicMock()
    llm_mock.health_check = AsyncMock(return_value={"status": "healthy", "message": "ok"})
    os_mock = MagicMock()
    os_mock.health_check.return_value = True
    os_mock.setup_indices.return_value = {"hybrid_index": False}
    os_mock.client.count.return_value = {"count": 0}
    os_mock.get_index_stats.return_value = {"index_name": "arxiv-papers", "document_count": 0}
    db_mock = MagicMock()
    db_session = MagicMock()
    db_mock.get_session.return_value.__enter__.return_value = db_session
    db_mock.get_session.return_value.__exit__.return_value = None

    with (
        patch("src.main.get_settings", return_value=SimpleNamespace(
            sentry_dsn="",
            sentry_environment="development",
            sentry_traces_sample_rate=0.1,
            app_version="0.1.0",
            environment="development",
            service_name="rag_api",
            llm_provider="bedrock",
            cors_origins="",
            rate_limit=SimpleNamespace(enabled=False),
        )),
        patch("src.main.make_database", return_value=db_mock),
        patch("src.main.make_opensearch_client", return_value=os_mock),
        patch("src.main.make_arxiv_client", return_value=MagicMock()),
        patch("src.main.make_pdf_parser_service", return_value=MagicMock()),
        patch("src.main.make_embeddings_service", return_value=MagicMock()),
        patch("src.main.make_llm_client", return_value=llm_mock),
        patch("src.main.make_langfuse_tracer", return_value=MagicMock()),
        patch("src.main.make_cache_client", return_value=None),
        patch("src.main.make_telegram_service", return_value=None),
    ):
        with TestClient(app) as client:
            response = client.get("/api/v1/health")
            assert response.status_code == 200
            assert response.json()["status"] == "ok"


def test_init_sentry_with_dsn_initializes_real_client_with_pii_disabled():
    settings = SimpleNamespace(
        sentry_dsn="https://public@example.ingest.sentry.io/1",
        sentry_environment="production",
        sentry_traces_sample_rate=0.1,
    )
    scope = sentry_sdk.get_global_scope()
    previous = scope.client
    with patch("sentry_sdk.client.make_transport", return_value=MagicMock()) as make_transport:
        try:
            assert sentry_observability.init_sentry(settings) is True
            client = scope.client
            assert client.is_active()
            assert client.transport is make_transport.return_value
            assert client.options["dsn"] == settings.sentry_dsn
            assert client.options["environment"] == settings.sentry_environment
            collection = client.options["data_collection"]
            assert collection["user_info"] is False
            assert collection["cookies"]["mode"] == collection["url_query_params"]["mode"] == "off"
            assert collection["http_bodies"] == []
            assert collection["gen_ai"] == {"inputs": False, "outputs": False}
            assert callable(client.options["traces_sampler"])
            assert client.options["before_send"] is sentry_observability.scrub_sentry_event
            assert {"fastapi", "starlette"} <= client.integrations.keys()
        finally:
            if scope.client is not previous:
                try:
                    scope.client.close()
                finally:
                    scope.set_client(previous)


def test_traces_sampler_drops_health_and_options_and_samples_api_routes():
    sampler = sentry_observability.make_traces_sampler(0.1)

    assert sampler({"asgi_scope": {"method": "GET", "path": "/health"}}) == 0.0
    assert sampler({"asgi_scope": {"method": "GET", "path": "/api/v1/health"}}) == 0.0
    assert sampler({"asgi_scope": {"method": "OPTIONS", "path": "/api/v1/ask"}}) == 0.0
    assert sampler({"transaction_context": {"name": "/api/v1/health"}}) == 0.0

    assert sampler({"asgi_scope": {"method": "POST", "path": "/api/v1/ask"}}) == 0.1
    assert sampler({"transaction_context": {"name": "/api/v1/ask"}}) == 0.1


def test_before_send_strips_sensitive_headers_and_client_noise():
    event = {
        "request": {
            "headers": {
                "Authorization": "Bearer secret-jwt",
                "authorization": "Bearer duplicate",
                "Cookie": "session=abc",
                "webhook-signature": "v1,sig",
                "X-Api-Key": "secret-key",
                "Content-Type": "application/json",
            },
            "cookies": {"session": "abc"},
            "env": {"HTTP_AUTHORIZATION": "Bearer secret-jwt", "SERVER_NAME": "api"},
        },
        "user": {"id": "user_123", "email": "user@example.com", "ip_address": "1.2.3.4"},
    }

    scrubbed = sentry_observability.scrub_sentry_event(event)
    assert scrubbed is not None
    headers = scrubbed["request"]["headers"]
    assert "Authorization" not in headers
    assert "authorization" not in headers
    assert "Cookie" not in headers
    assert "webhook-signature" not in headers
    assert "X-Api-Key" not in headers
    assert headers["Content-Type"] == "application/json"
    assert "cookies" not in scrubbed["request"]
    assert "HTTP_AUTHORIZATION" not in scrubbed["request"]["env"]
    assert scrubbed["request"]["env"]["SERVER_NAME"] == "api"
    assert scrubbed["user"] == {"id": "user_123"}

    # List-style header pairs are also scrubbed.
    list_event = {
        "request": {
            "headers": [
                ("authorization", "Bearer secret"),
                ("webhook-signature", "v1,sig"),
                ("accept", "application/json"),
            ]
        }
    }
    scrubbed_list = sentry_observability.scrub_sentry_event(list_event)
    assert scrubbed_list["request"]["headers"] == [("accept", "application/json")]

    # Expected 404/429/422 errors are dropped, while 500/unexpected errors pass through.
    for code in (404, 429):
        exc = HTTPException(status_code=code, detail="noise")
        assert sentry_observability.scrub_sentry_event({"request": {}}, {"exc_info": (type(exc), exc, None)}) is None

    val_exc = RequestValidationError([])
    assert sentry_observability.scrub_sentry_event({"request": {}}, {"exc_info": (type(val_exc), val_exc, None)}) is None

    err = RuntimeError("database down")
    assert sentry_observability.scrub_sentry_event({"request": {}}, {"exc_info": (RuntimeError, err, None)}) is not None
