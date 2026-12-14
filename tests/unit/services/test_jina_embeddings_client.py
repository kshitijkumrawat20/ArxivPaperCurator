import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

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


def test_embed_passages_caps_sub_batches_at_32():
    client = JinaEmbeddingsClient("test-key", min_interval_seconds=0)
    calls = []

    async def fake_post(_url, *, json, **_kwargs):
        calls.append(json["input"])
        return response(200, embedding_count=len(json["input"]))

    client.client.post = AsyncMock(side_effect=fake_post)
    texts = [f"passage {index}" for index in range(70)]

    embeddings = asyncio.run(client.embed_passages(texts, batch_size=100))

    assert [len(batch) for batch in calls] == [32, 32, 6]
    assert len(embeddings) == len(texts)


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
