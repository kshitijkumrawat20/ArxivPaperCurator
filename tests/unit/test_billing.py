import base64
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from dodopayments import APIError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from standardwebhooks import Webhook

from src import dependencies
from src.models.billing import BillingCheckout, CreditTransaction
from src.models.paper_brief import PaperBrief
from src.models.user_profile import UserProfile
from src.routers import billing
from src.services.billing import dodo_adapter


@pytest.fixture
def setup(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'billing.db'}")
    for model in (UserProfile, BillingCheckout, CreditTransaction, PaperBrief):
        model.__table__.create(engine)
    sessions = sessionmaker(engine)
    user = dependencies.AuthenticatedUser("reader", None)
    settings = SimpleNamespace(
        dodo_payments_api_key="test",
        dodo_payments_environment="test_mode",
        dodo_payments_webhook_key=base64.b64encode(b"unit-test-key").decode(),
        dodo_payments_return_url="https://example.org/pricing?checkout=success",
        dodo_product_starter_id="test-starter",
        dodo_product_researcher_id="test-researcher",
        rate_limit=SimpleNamespace(enabled=False),
    )
    app = FastAPI()
    app.include_router(billing.router)
    app.state.settings = settings
    app.state.database = SimpleNamespace(get_session=sessions)
    app.dependency_overrides[dependencies.get_optional_user] = lambda: user
    app.dependency_overrides[dependencies.get_settings] = lambda: settings
    with TestClient(app) as http:
        yield SimpleNamespace(http=http, db=sessions, settings=settings, user=user, app=app)
    engine.dispose()


@pytest.fixture
def purchase(setup, monkeypatch):
    sdk = AsyncMock()
    sdk.__aenter__.return_value = sdk
    sdk.checkout_sessions.create.return_value = SimpleNamespace(session_id="session", checkout_url="https://checkout.example/")
    with monkeypatch.context() as patch:
        patch.setattr(dodo_adapter, "AsyncDodoPayments", lambda **kwargs: sdk)
        response = setup.http.post("/billing/checkout", json={"pack_id": "starter"})
    assert response.status_code == 200, response.text
    assert response.json() == {"session_id": "session", "checkout_url": "https://checkout.example/"}
    checkout = sdk.checkout_sessions.create.await_args.kwargs
    assert checkout["return_url"] == setup.settings.dodo_payments_return_url
    assert checkout["product_cart"] == [{"product_id": "test-starter", "quantity": 1}]
    assert checkout["metadata"]["user_id"] == "reader"
    return {"payment_id": "pay", "checkout_session_id": "session", "product_cart": checkout["product_cart"],
            "metadata": checkout["metadata"], "total_amount": 900, "currency": "USD"}


def deliver(setup, event, data, delivery="delivery", tamper=False):
    now = datetime.now(timezone.utc)
    payload = json.dumps({"type": event, "timestamp": now.isoformat(), "business_id": "biz", "data": data}).encode()
    signature = Webhook(setup.settings.dodo_payments_webhook_key).sign(delivery, now, payload)
    return setup.http.post("/billing/webhooks/dodo", content=payload + (b" " if tamper else b""),
                           headers={"webhook-id": delivery, "webhook-signature": signature,
                                    "webhook-timestamp": str(int(now.timestamp()))})


def test_checkout_settlement_replay_and_usage(setup, purchase):
    assert setup.http.get("/billing/packs").json()["balance"] == 10
    # Even a validly signed metadata credit count is never the source of the grant.
    purchase["metadata"]["credits"] = "10000"
    for delivery in ("payment-1", "payment-1", "redelivery"):
        result = deliver(setup, "payment.succeeded", purchase, delivery)
        assert result.status_code == 200, result.text
    assert setup.http.get("/billing/packs").json()["balance"] == 160
    with setup.db() as db:
        dependencies.deduct_user_credit(db, setup.user)
    rows = setup.http.get("/billing/history").json()
    assert [(r["type"], r["delta"], r["balance_after"]) for r in rows] == [
        ("usage_debit", -1, 159), ("purchase", 150, 160), ("signup_grant", 10, 10)]


def test_rejects_tampered_body_and_wrong_cart(setup, purchase):
    assert deliver(setup, "payment.succeeded", purchase, tamper=True).status_code == 400
    purchase["product_cart"][0]["product_id"] = "different-product"
    assert deliver(setup, "payment.succeeded", purchase).status_code == 400
    assert setup.http.get("/billing/packs").json()["balance"] == 10


def test_failed_payment_and_out_of_order_refunds(setup, purchase):
    refund = {"payment_id": "pay", "refund_id": "ref1", "amount": 300, "currency": "USD", "is_partial": True}
    assert deliver(setup, "refund.succeeded", refund, "early").status_code == 503
    assert deliver(setup, "payment.failed", purchase, "failed").is_success
    with setup.db() as db:
        assert db.query(BillingCheckout).one().status == "failed"
    assert deliver(setup, "payment.succeeded", purchase, "paid").is_success
    assert deliver(setup, "payment.failed", purchase, "late-failed").is_success
    for event_id in ("ref1-first", "ref1-again"):
        assert deliver(setup, "refund.succeeded", refund, event_id).is_success
    assert setup.http.get("/billing/packs").json()["balance"] == 110
    with setup.db() as db:
        from src.services.billing.ledger import lock_profile, record_change
        record_change(db, lock_profile(db, "reader"), -100, "usage_debit")
        db.commit()
    refund.update(refund_id="ref2", is_partial=False)
    assert deliver(setup, "refund.succeeded", refund, "ref2").is_success
    assert setup.http.get("/billing/packs").json()["balance"] == 0
    with setup.db() as db:
        assert db.query(BillingCheckout).one().status == "refunded"


def test_legacy_opening_balance_and_anonymous_access(setup):
    with setup.db() as db:
        db.add(UserProfile(user_id="reader", daily_credits_remaining=4))
        db.commit()
    for _ in range(2):
        assert setup.http.get("/billing/packs").json()["balance"] == 4
    assert [r["type"] for r in setup.http.get("/billing/history").json()] == ["adjustment"]
    setup.app.dependency_overrides[dependencies.get_optional_user] = lambda: None
    assert setup.http.get("/billing/packs").json()["balance"] is None
    assert setup.http.get("/billing/history").status_code == 401
    assert setup.http.post("/billing/checkout", json={"pack_id": "starter"}).status_code == 401


def test_ask_paper_charges_only_successful_signed_in_answers(setup, monkeypatch):
    from src.routers import paper

    setup.app.include_router(paper.router)
    for dep in (dependencies.get_opensearch_client, dependencies.get_embeddings_service,
                dependencies.get_ollama_client, dependencies.get_langfuse_tracer):
        setup.app.dependency_overrides[dep] = lambda: MagicMock()
    answer = {"query": "Why?", "answer": "Evidence.", "arxiv_id": "1706.03762", "source_url": "https://arxiv.org",
              "chunks_used": 1, "retrieval_mode": "bm25", "evidence": []}
    ask = AsyncMock(return_value=answer)
    monkeypatch.setattr(paper.PaperScopedRAGService, "ask", ask)
    path = "/papers/1706.03762/ask"
    assert setup.http.post(path, json={"query": "Why?"}).status_code == 200
    ask.side_effect = paper.PaperGenerationUnavailableError("Unavailable")
    assert setup.http.post(path, json={"query": "Why?"}).status_code == 503
    assert setup.http.get("/billing/packs").json()["balance"] == 9
    setup.app.dependency_overrides[dependencies.get_optional_user] = lambda: None
    assert setup.http.post(path, json={"query": "Why?"}).status_code == 401


@pytest.mark.parametrize("paid_amount", [1900, 0], ids=["full-price", "free-promo"])
def test_researcher_pack_checkout_settlement_and_history(setup, monkeypatch, paid_amount):
    sdk = AsyncMock()
    sdk.__aenter__.return_value = sdk
    sdk.checkout_sessions.create.return_value = SimpleNamespace(
        session_id="sess_res",
        checkout_url="https://checkout.example/researcher",
    )
    with monkeypatch.context() as patch:
        patch.setattr(dodo_adapter, "AsyncDodoPayments", lambda **kwargs: sdk)
        res = setup.http.post("/billing/checkout", json={"pack_id": "researcher"})
    assert res.status_code == 200
    checkout_kwargs = sdk.checkout_sessions.create.await_args.kwargs
    assert checkout_kwargs["product_cart"] == [{"product_id": "test-researcher", "quantity": 1}]
    payload = {
        "payment_id": "pay_res",
        "checkout_session_id": "sess_res",
        "product_cart": checkout_kwargs["product_cart"],
        "metadata": checkout_kwargs["metadata"],
        "total_amount": paid_amount,
        "currency": "USD",
    }
    assert deliver(setup, "payment.succeeded", payload, "deliv-res").status_code == 200
    assert deliver(setup, "payment.succeeded", payload, "redelivery-res").status_code == 200
    with setup.db() as db:
        assert db.query(BillingCheckout).one().paid_amount == paid_amount
    assert setup.http.get("/billing/packs").json()["balance"] == 410
    history = setup.http.get("/billing/history").json()
    assert history[0]["type"] == "purchase"
    assert history[0]["delta"] == 400
    assert history[0]["pack_id"] == "researcher"


@pytest.mark.parametrize("amount", [-1, True, False, None, "0", 1.5])
def test_invalid_paid_amount_does_not_grant_credits(setup, purchase, amount):
    purchase["total_amount"] = amount
    response = deliver(setup, "payment.succeeded", purchase)
    assert response.status_code == 400
    assert setup.http.get("/billing/packs").json()["balance"] == 10


def test_checkout_configuration_and_provider_failures(setup, monkeypatch):
    setup.settings.dodo_product_starter_id = ""
    assert setup.http.post("/billing/checkout", json={"pack_id": "starter"}).status_code == 503

    setup.settings.dodo_product_starter_id = "test-starter"
    sdk = AsyncMock()
    sdk.__aenter__.return_value = sdk
    sdk.checkout_sessions.create.side_effect = APIError(
        "upstream error",
        httpx.Request("POST", "https://test.dodopayments.com/checkouts"),
        body=None,
    )
    with monkeypatch.context() as patch:
        patch.setattr(dodo_adapter, "AsyncDodoPayments", lambda **kwargs: sdk)
        assert setup.http.post("/billing/checkout", json={"pack_id": "starter"}).status_code == 502


def test_webhook_handles_empty_api_key_unknown_events_and_bad_secrets(setup, purchase):
    setup.settings.dodo_payments_api_key = ""
    assert deliver(setup, "payment.succeeded", purchase, "deliv-no-apikey").status_code == 200
    assert setup.http.get("/billing/packs").json()["balance"] == 160

    # Unknown event types are accepted without error or mutation.
    assert deliver(setup, "payout.created", {"id": "po_1"}, "deliv-unknown").status_code == 200

    # Invalid JSON object payload (non-object) returns 400 rather than 500.
    now = datetime.now(timezone.utc)
    raw = b"[]"
    sig = Webhook(setup.settings.dodo_payments_webhook_key).sign("deliv-bad", now, raw)
    bad = setup.http.post(
        "/billing/webhooks/dodo",
        content=raw,
        headers={"webhook-id": "deliv-bad", "webhook-signature": sig, "webhook-timestamp": str(int(now.timestamp()))},
    )
    assert bad.status_code == 400

    # Empty webhook secret returns 503 cleanly.
    setup.settings.dodo_payments_webhook_key = "whsec_"
    empty_secret_res = setup.http.post(
        "/billing/webhooks/dodo",
        content=b"{}",
        headers={"webhook-id": "deliv-empty-secret", "webhook-signature": "v1,dummy", "webhook-timestamp": str(int(now.timestamp()))},
    )
    assert empty_secret_res.status_code == 503


def test_deep_dive_returns_credits_exhausted_when_balance_is_zero(setup, monkeypatch):
    from src.routers import paper

    setup.app.include_router(paper.router)
    for dep in (dependencies.get_opensearch_client, dependencies.get_embeddings_service, dependencies.get_ollama_client):
        setup.app.dependency_overrides[dep] = lambda: MagicMock()
    with setup.db() as db:
        profile = dependencies.ensure_user_profile(db, setup.user)
        profile.daily_credits_remaining = 0
        db.commit()
    resp = setup.http.post("/papers/1706.03762/deep-dive", json={})
    assert resp.status_code == 429
    assert resp.json()["detail"]["code"] == "credits_exhausted"
