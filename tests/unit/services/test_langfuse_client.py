from types import SimpleNamespace

import pytest

from src.services.langfuse.client import LangfuseTracer


class _Observation:
    def __enter__(self):
        return SimpleNamespace(update=lambda **kwargs: None)

    def __exit__(self, exc_type, exc_value, traceback):
        return False


class _Client:
    def start_as_current_observation(self, **kwargs):
        return _Observation()


class _FeedbackClient:
    def __init__(self):
        self.calls = []

    def create_score(self, **kwargs):
        self.calls.append(("create_score", kwargs))

    def score(self, **kwargs):
        self.calls.append(("score", kwargs))

    def flush(self):
        self.calls.append(("flush", {}))


def _tracer_with_client(client):
    tracer = object.__new__(LangfuseTracer)
    tracer.client = client
    return tracer


@pytest.mark.parametrize("error", [ValueError("generation failed"), RuntimeError("request failed")])
def test_trace_rag_request_propagates_request_errors(error: Exception) -> None:
    tracer = _tracer_with_client(_Client())

    with pytest.raises(type(error), match=str(error)):
        with tracer.trace_rag_request("question", user_id="api_user"):
            raise error


def test_submit_feedback_creates_score_and_flushes():
    client = _FeedbackClient()
    tracer = _tracer_with_client(client)

    assert tracer.submit_feedback(
        trace_id="trace-123",
        score=0.8,
        name="user-feedback",
        comment="Helpful",
    )

    assert client.calls == [
        ("create_score", {
            "trace_id": "trace-123",
            "name": "user-feedback",
            "value": 0.8,
            "comment": "Helpful",
        }),
        ("flush", {}),
    ]


def test_submit_feedback_falls_back_to_legacy_score_and_flushes():
    class LegacyFeedbackClient:
        def __init__(self):
            self.calls = []

        def score(self, **kwargs):
            self.calls.append(("score", kwargs))

        def flush(self):
            self.calls.append(("flush", {}))

    client = LegacyFeedbackClient()
    tracer = _tracer_with_client(client)

    assert tracer.submit_feedback(trace_id="trace-456", score=1.0)
    assert client.calls == [
        ("score", {
            "trace_id": "trace-456",
            "name": "user-feedback",
            "value": 1.0,
            "comment": None,
        }),
        ("flush", {}),
    ]
