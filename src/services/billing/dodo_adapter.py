import json
from uuid import UUID

from dodopayments import AsyncDodoPayments
from fastapi import HTTPException
from standardwebhooks.webhooks import EmptyWebhookSecretError, WebhookVerificationError

from src.models.billing import BillingCheckout, CreditTransaction
from src.services.billing.catalog import PACKS
from src.services.billing.ledger import lock_profile, record_change


def client(settings):
    if not settings.dodo_payments_api_key:
        raise HTTPException(503, "Checkout is temporarily unavailable")
    return AsyncDodoPayments(
        bearer_token=settings.dodo_payments_api_key,
        environment=settings.dodo_payments_environment,
        webhook_key=settings.dodo_payments_webhook_key,
    )


async def create_session(settings, order):
    async with client(settings) as sdk:
        session = await sdk.checkout_sessions.create(
            product_cart=[{"product_id": order.product_id, "quantity": 1}],
            metadata={
                "user_id": order.user_id,
                "pack_id": order.pack_id,
                "credits": str(order.credits_amount),
                "order_id": str(order.id),
            },
            return_url=settings.dodo_payments_return_url,
        )
    if not session.checkout_url or not session.session_id:
        raise HTTPException(502, "Checkout provider did not return a session")
    return session


async def verify_event(settings, body, headers):
    if not settings.dodo_payments_webhook_key:
        raise HTTPException(503, "Webhook verification is not configured")
    try:
        async with AsyncDodoPayments(
            bearer_token=settings.dodo_payments_api_key or "webhook-only",
            environment=settings.dodo_payments_environment,
            webhook_key=settings.dodo_payments_webhook_key,
        ) as sdk:
            event = sdk.webhooks.unwrap(
                body,
                headers={
                    k: headers.get(k, "")
                    for k in ("webhook-id", "webhook-signature", "webhook-timestamp")
                },
            )
    except EmptyWebhookSecretError as exc:
        raise HTTPException(503, "Webhook verification is not configured") from exc
    except (WebhookVerificationError, ValueError, RuntimeError) as exc:
        raise HTTPException(400, "Invalid webhook signature or body") from exc
    if not hasattr(event, "model_dump"):
        raise HTTPException(400, "Invalid webhook signature or body")
    # Read the verified JSON directly: SDK serialization can turn false/true
    # into 0/1 for integer fields, losing the distinction for free checkouts.
    payload = json.loads(body)
    if not isinstance(payload, dict) or not isinstance(payload.get("type"), str) or not isinstance(payload.get("data"), dict):
        raise HTTPException(400, "Invalid webhook signature or body")
    return payload


def apply_event(db, event, delivery_id):
    kind = event["type"]
    if kind not in {"payment.succeeded", "payment.failed", "refund.succeeded"}:
        return
    if db.query(CreditTransaction.id).filter_by(external_event_id=delivery_id).first():
        return
    data = event["data"]
    payment_id = data.get("payment_id")
    if not payment_id:
        raise HTTPException(400, "Missing payment ID")
    orders = db.query(BillingCheckout).filter_by(provider="dodo").with_for_update()
    if kind == "refund.succeeded":
        order = orders.filter_by(provider_payment_id=payment_id).one_or_none()
        if order is None:
            raise HTTPException(503, "Original payment has not been recorded yet")
        apply_refund(db, order, data, delivery_id)
    else:
        metadata = data.get("metadata") or {}
        if not metadata.get("order_id"):
            return  # Other products sold by the same business.
        order = orders.filter_by(id=UUID(metadata["order_id"])).one_or_none()
        if order is None:
            raise HTTPException(503, "Checkout is not yet recorded")
        if (
            metadata.get("user_id") != order.user_id
            or metadata.get("pack_id") != order.pack_id
            or data.get("checkout_session_id") != order.provider_session_id
        ):
            raise HTTPException(400, "Payment does not match checkout")
        if kind == "payment.failed":
            if order.status == "pending":
                order.status = "failed"
        elif order.status not in {"completed", "refunded"}:
            pack = PACKS.get(order.pack_id)
            if pack is None or pack["credits"] != order.credits_amount:
                raise HTTPException(400, "Unknown credit pack")
            cart = data.get("product_cart") or []
            if len(cart) != 1 or cart[0].get("product_id") != order.product_id or cart[0].get("quantity") != 1:
                raise HTTPException(400, "Payment product does not match checkout")
            amount = data.get("total_amount")
            if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0 or not data.get("currency"):
                raise HTTPException(400, "Invalid paid amount")
            profile = lock_profile(db, order.user_id)
            if profile is None:
                raise HTTPException(503, "User profile not found")
            record_change(
                db,
                profile,
                pack["credits"],
                "purchase",
                provider="dodo",
                external_event_id=delivery_id,
                external_payment_id=payment_id,
                details={"pack_id": order.pack_id, "session_id": order.provider_session_id},
            )
            order.status = "completed"
            order.provider_payment_id = payment_id
            order.paid_amount = amount
            order.paid_currency = data["currency"]
    db.commit()


def apply_refund(db, order, data, delivery_id):
    if not data.get("refund_id"):
        raise HTTPException(400, "Missing refund ID")
    key = "dodo:refund:" + data["refund_id"]
    if db.query(CreditTransaction.id).filter_by(business_key=key).first():
        return
    if order.paid_amount is None or order.paid_amount <= 0 or not order.paid_currency:
        raise HTTPException(400, "Original payment has not settled")
    previous = order.refunded_amount
    if data.get("is_partial") is False:
        total = order.paid_amount
    else:
        amount = data.get("amount")
        if data.get("currency") != order.paid_currency or not isinstance(amount, int) or amount <= 0:
            raise HTTPException(400, "Refund amount or currency does not match payment")
        total = min(order.paid_amount, previous + amount)
    if total <= previous:
        return
    # Round cumulatively so multiple partial refunds sum to exactly one pack.
    credits = total * order.credits_amount // order.paid_amount - previous * order.credits_amount // order.paid_amount
    profile = lock_profile(db, order.user_id)
    if profile is None:
        raise HTTPException(503, "User profile not found")
    record_change(
        db,
        profile,
        -min(profile.daily_credits_remaining, credits),
        "refund",
        provider="dodo",
        external_event_id=delivery_id,
        external_payment_id=order.provider_payment_id,
        business_key=key,
        details={"pack_id": order.pack_id, "refund_id": data["refund_id"]},
    )
    order.refunded_amount = total
    if total == order.paid_amount:
        order.status = "refunded"
