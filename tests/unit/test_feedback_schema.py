from src.schema.api.ask import FeedbackRequest


def test_feedback_request_accepts_both_comment_field_names():
    canonical = FeedbackRequest(trace_id="trace-1", score=1, comments="Helpful")
    singular = FeedbackRequest(trace_id="trace-2", score=0, comment="Clear")

    assert canonical.comments == "Helpful"
    assert singular.comments == "Clear"
