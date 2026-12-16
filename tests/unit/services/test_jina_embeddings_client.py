import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from src.services.embeddings import jina_client as module

from src.services.embeddings.jina_client import JinaEmbeddingsClient


def response(status_code, *, headers=None, embedding_count=1):
    return httpx.Response(
        status_code,
        headers=headers,
        json={
            "model": "jina-embeddings-v3",
            "usage": {"total_tokens": 1},
            "data": [
                {"embedding": [float(index)]}
                for index in range(embedding_count)
            ],
        },
        request=httpx.Request("POST", "https://api.jina.ai/v1/embeddings"),
    )


def test_embed_query_retries_429_using_retry_after_and_retries_transient_5xx():
    client = JinaEmbeddingsClient("test-key", min_interval_seconds=0)
    client.client.post = AsyncMock(
        side_effect=[
            response(429, headers={"Retry-After": "2"}),
            response(503, headers={"Retry-After": "not-a-number"}),
            response(200),
        ]
    )

    sleep = AsyncMock(return_value=None)
    with (
        patch("src.services.embeddings.jina_client.asyncio.sleep", new=sleep),
        patch(
            "src.services.embeddings.jina_client.random.uniform",
            return_value=6.0,
        ) as jitter,
    ):
        embedding = asyncio.run(client.embed_query("query"))

    assert embedding == [0.0]
    assert client.client.post.await_count == 3
    assert [call.args[0] for call in sleep.call_args_list] == [2.0, 6.0]
    jitter.assert_called_once_with(5.4, 6.6000000000000005)


@pytest.mark.parametrize("api_key", ["test-key", ""])
def test_embed_passages_caps_sub_batches_at_16(api_key):
    client = JinaEmbeddingsClient(api_key, min_interval_seconds=0)
    calls = []

    async def fake_post(_url, *, json, **_kwargs):
        calls.append(json["input"])
        return httpx.Response(200, json={"data": [{"embedding": [float(text.split()[-1])]} for text in json["input"]]},
            request=httpx.Request("POST", _url))

    client.client.post = AsyncMock(side_effect=fake_post)
    texts = [f"passage {index}" for index in range(70)]

    embeddings = asyncio.run(client.embed_passages(texts, batch_size=100))

    assert [len(batch) for batch in calls] == [16, 16, 16, 16, 6]
    assert embeddings == [[float(index)] for index in range(70)]


def test_embed_passages_sanitizes_empty_and_truncates_oversized_text():
    client = JinaEmbeddingsClient("test-key", min_interval_seconds=0)
    sent_batches = []

    async def fake_post(_url, *, json, **_kwargs):
        sent_batches.append(json["input"])
        return response(200, embedding_count=len(json["input"]))

    client.client.post = AsyncMock(side_effect=fake_post)
    oversized = "x" * 24001

    asyncio.run(client.embed_passages([" \t\n", oversized]))

    assert sent_batches == [[" ", "x" * 24000]]


def test_transient_server_errors_use_exponential_backoff_for_four_retries():
    client = JinaEmbeddingsClient("test-key", min_interval_seconds=0)
    client.client.post = AsyncMock(
        side_effect=[
            response(502),
            response(503),
            response(504),
            response(502),
            response(200),
        ]
    )
    sleep = AsyncMock(return_value=None)

    with (
        patch("src.services.embeddings.jina_client.asyncio.sleep", new=sleep),
        patch(
            "src.services.embeddings.jina_client.random.uniform",
            side_effect=[3.0, 6.0, 12.0, 24.0],
        ) as jitter,
    ):
        embedding = asyncio.run(client.embed_query("query"))

    assert embedding == [0.0]
    assert client.client.post.await_count == 5
    assert [call.args[0] for call in sleep.call_args_list] == [3.0, 6.0, 12.0, 24.0]
    assert jitter.call_count == 4


def test_embedding_calls_are_spaced_by_configured_minimum_interval():
    client = JinaEmbeddingsClient("test-key", min_interval_seconds=1.5)
    client.client.post = AsyncMock(side_effect=[response(200), response(200)])
    sleep = AsyncMock(return_value=None)

    async def embed_twice():
        await client.embed_query("first")
        await client.embed_query("second")

    with (
        patch("src.services.embeddings.jina_client.asyncio.sleep", new=sleep),
        patch(
            "src.services.embeddings.jina_client.time",
            new=SimpleNamespace(
                monotonic=iter([0.0, 0.0, 0.2, 0.2]).__next__
            ),
        ),
    ):
        asyncio.run(embed_twice())

    sleep.assert_awaited_once_with(1.3)


@pytest.fixture(autouse=True)
def reset_quota_circuit(monkeypatch):
    monkeypatch.setattr(module, "_cloud_quota_exhausted", False)
    monkeypatch.setattr(module, "_consecutive_exhausted_429", 0)


def test_primary_success():
    client = JinaEmbeddingsClient("cloud", min_interval_seconds=0)
    client.client.post = AsyncMock(return_value=response(200))
    assert asyncio.run(client.embed_query("query")) == [0.0]
    call = client.client.post.call_args
    assert call.args == ("https://api.jina.ai/v1/embeddings",)
    assert call.kwargs["headers"]["Authorization"] == "Bearer cloud"


@pytest.mark.parametrize("status", [401, 402, 403])
def test_auth_and_quota_failover(status):
    client = JinaEmbeddingsClient("cloud", min_interval_seconds=0, fallback_api_key="space")
    client.client.post = AsyncMock(side_effect=[response(status), response(200)])
    assert asyncio.run(client.embed_query("query")) == [0.0]
    primary, fallback = client.client.post.call_args_list
    assert fallback.args == (client.fallback_embed_url,)
    assert fallback.kwargs["json"] == primary.kwargs["json"] == {
        "model": "jina-embeddings-v3", "input": ["query"], "task": "retrieval.query", "dimensions": 1024,
    }
    assert fallback.kwargs["headers"] == {"X-API-Key": "space"}
    assert fallback.kwargs["timeout"] == 120.0
    if status == 402:
        other = JinaEmbeddingsClient("cloud")
        other.client.post = AsyncMock(return_value=response(200))
        asyncio.run(other.embed_query("next"))
        assert other.client.post.call_args.args == (other.fallback_embed_url,)


def test_exhausted_429_twice_opens_sticky_circuit():
    client = JinaEmbeddingsClient("cloud", min_interval_seconds=0)
    client.client.post = AsyncMock(side_effect=[response(429) for _ in range(5)] + [response(200)] +
                                  [response(429) for _ in range(5)] + [response(200), response(200)])
    with patch.object(module.asyncio, "sleep", new=AsyncMock()):
        asyncio.run(client.embed_query("first"))
        assert not module._cloud_quota_exhausted
        asyncio.run(client.embed_query("second"))
        assert module._cloud_quota_exhausted
        asyncio.run(client.embed_query("third"))
    assert client.client.post.await_count == 13
    assert client.client.post.call_args.args == (client.fallback_embed_url,)


@pytest.mark.parametrize("status", [500, 503])
def test_exhausted_server_errors_fall_back(status):
    client = JinaEmbeddingsClient("cloud", min_interval_seconds=0)
    client.client.post = AsyncMock(side_effect=[response(status) for _ in range(5)] + [response(200)])
    with patch.object(module.asyncio, "sleep", new=AsyncMock()):
        assert asyncio.run(client.embed_query("query")) == [0.0]
    assert not module._cloud_quota_exhausted
    assert client.client.post.call_args.args == (client.fallback_embed_url,)


def test_empty_key_uses_fallback_data_only_response():
    client = JinaEmbeddingsClient("")
    client.client.post = AsyncMock(return_value=httpx.Response(200, json={"data": [{"embedding": [1.0]}]},
        request=httpx.Request("POST", client.fallback_embed_url)))
    assert asyncio.run(client.embed_passages(["passage"])) == [[1.0]]
    assert client.client.post.call_args.args == (client.fallback_embed_url,)


def test_quota_body_opens_circuit():
    client = JinaEmbeddingsClient("cloud")
    quota = httpx.Response(400, json={"error": "insufficient tokens"},
        request=httpx.Request("POST", "https://api.jina.ai/v1/embeddings"))
    client.client.post = AsyncMock(side_effect=[quota, response(200)])
    asyncio.run(client.embed_query("query"))
    assert module._cloud_quota_exhausted


@pytest.mark.parametrize("factory_name", ["make_embeddings_service", "make_embeddings_client"])
@pytest.mark.parametrize("key, expected", [("", "shared"), ("dedicated", "dedicated")])
def test_factory_resolves_fallback_key(factory_name, key, expected):
    from src.services.embeddings import factory
    settings = SimpleNamespace(jina_api_key="cloud", JINA_FALLBACK_EMBED_URL="https://space/embed",
        JINA_FALLBACK_API_KEY=key, DOCLING_API_KEY="shared", JINA_FALLBACK_TIMEOUT_SECONDS=120.0)
    with patch.object(factory, "JinaEmbeddingsClient") as constructor:
        getattr(factory, factory_name)(settings)
    assert constructor.call_args.kwargs["fallback_api_key"] == expected


@pytest.mark.parametrize("env_key", [None, "", " dedicated "])
@pytest.mark.parametrize("explicit_key", [None, "", " explicit "])
@pytest.mark.asyncio
async def test_direct_client_resolves_fallback_credentials(monkeypatch, env_key, explicit_key):
    monkeypatch.setenv("DOCLING_API_KEY", " shared ")
    monkeypatch.delenv("JINA_FALLBACK_API_KEY", raising=False)
    if env_key is not None:
        monkeypatch.setenv("JINA_FALLBACK_API_KEY", env_key)
    kwargs = {} if explicit_key is None else {"fallback_api_key": explicit_key}
    async with JinaEmbeddingsClient(api_key="", **kwargs) as client:
        client.client.post = AsyncMock(return_value=response(200))
        assert await client.embed_query("query") == [0.0]
        expected = (explicit_key or env_key or "shared").strip()
        assert client.client.post.call_args.kwargs["headers"] == {"X-API-Key": expected}


@pytest.mark.parametrize("env_url", [None, "", "https://custom-space.example/embed"])
@pytest.mark.parametrize("explicit_url", [None, "https://explicit.example/embed",
    "https://kshitijk20-reddit-hack.hf.space/embed"])
@pytest.mark.asyncio
async def test_direct_client_fallback_url_precedence(monkeypatch, env_url, explicit_url):
    monkeypatch.delenv("JINA_FALLBACK_EMBED_URL", raising=False)
    if env_url is not None:
        monkeypatch.setenv("JINA_FALLBACK_EMBED_URL", env_url)
    kwargs = {} if explicit_url is None else {"fallback_embed_url": explicit_url}
    async with JinaEmbeddingsClient(api_key="", **kwargs) as client:
        client.client.post = AsyncMock(return_value=response(200))
        await client.embed_query("query")
        expected = explicit_url or env_url or "https://kshitijk20-reddit-hack.hf.space/embed"
        assert client.client.post.call_args.args == (expected,)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [502, 503, 504, 429, httpx.ReadTimeout, httpx.ConnectTimeout, httpx.RemoteProtocolError])
async def test_fallback_recovers_after_transient_failure(failure):
    first = response(failure) if isinstance(failure, int) else failure("transient")
    async with JinaEmbeddingsClient("") as client:
        client.client.post = AsyncMock(side_effect=[first, response(200)])
        with patch.object(module.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            assert await client.embed_query("query") == [0.0]
        sleep.assert_awaited_once_with(10.0)
        assert client.client.post.await_count == 2
        assert client.client.post.await_args_list[0] == client.client.post.await_args_list[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("succeeds", [True, False])
async def test_fallback_four_attempts_with_exponential_backoff(succeeds):
    async with JinaEmbeddingsClient("") as client:
        client.client.post = AsyncMock(side_effect=[response(502), response(503), httpx.ReadTimeout("slow"),
            response(200 if succeeds else 504)])
        with patch.object(module.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            if succeeds:
                assert await client.embed_query("query") == [0.0]
            else:
                with pytest.raises(httpx.HTTPStatusError):
                    await client.embed_query("query")
        assert client.client.post.await_count == 4
        assert [call.args[0] for call in sleep.await_args_list] == [10.0, 20.0, 40.0]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 401, 403, 422])
async def test_fallback_does_not_retry_permanent_errors(status):
    async with JinaEmbeddingsClient("") as client:
        client.client.post = AsyncMock(return_value=response(status))
        with patch.object(module.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            with pytest.raises(httpx.HTTPStatusError):
                await client.embed_query("query")
        assert client.client.post.await_count == 1
        sleep.assert_not_awaited()
