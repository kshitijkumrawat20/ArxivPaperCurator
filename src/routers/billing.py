from typing import Literal
from uuid import uuid4

from dodopayments import APIError
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from src.dependencies import CurrentUserDep, DatabaseDep, OptionalUserDep, SessionDep, SettingsDep, ensure_user_profile
from src.middleware import rate_limit
from src.models.billing import BillingCheckout, CreditTransaction
from src.services.billing import dodo_adapter
from src.services.billing.catalog import PACKS

router = APIRouter(prefix="/billing", tags=["Billing"])


class CheckoutRequest(BaseModel):
    pack_id: Literal["starter", "researcher"]


@router.get("/packs")
def list_packs(user: OptionalUserDep, db: SessionDep):
    balance = ensure_user_profile(db, user).daily_credits_remaining if user else None
    return {"balance": balance, "packs": [{"pack_id": key, "currency": "USD", **value} for key, value in PACKS.items()]}


@router.post("/checkout", dependencies=[Depends(rate_limit("paper"))])
async def checkout(body: CheckoutRequest, user: CurrentUserDep, database: DatabaseDep, settings: SettingsDep):
    pack = PACKS[body.pack_id]
    product = getattr(settings, f"dodo_product_{body.pack_id}_id").strip()
    if not settings.dodo_payments_api_key or not product or not settings.dodo_payments_webhook_key:
        raise HTTPException(503, "This credit pack is temporarily unavailable")
    order = BillingCheckout(
        id=uuid4(),
        user_id=user.user_id,
        pack_id=body.pack_id,
        product_id=product,
        credits_amount=pack["credits"],
        amount_cents=pack["amount_cents"],
        currency="USD",
        provider="dodo",
    )
    try:
        session = await dodo_adapter.create_session(settings, order)
    except APIError as exc:
        raise HTTPException(502, "Unable to start checkout. Please try again.") from exc

    def save_order():
        with database.get_session() as db:
            ensure_user_profile(db, user)
            order.provider_session_id = session.session_id
            db.add(order)
            db.commit()

    await run_in_threadpool(save_order)
    return {"checkout_url": session.checkout_url, "session_id": session.session_id}


@router.get("/history")
def history(user: CurrentUserDep, db: SessionDep):
    ensure_user_profile(db, user)
    rows = (
        db.query(CreditTransaction)
        .filter_by(user_id=user.user_id)
        .order_by(CreditTransaction.created_at.desc(), CreditTransaction.id.desc())
        .limit(50)
    )
    return [
        {
            "id": row.id,
            "type": row.tx_type,
            "delta": row.delta,
            "balance_after": row.balance_after,
            "created_at": row.created_at,
            "session_id": (row.details or {}).get("session_id"),
            "pack_id": (row.details or {}).get("pack_id"),
        }
        for row in rows
    ]


@router.post("/webhooks/dodo")
async def webhook(request: Request, database: DatabaseDep, settings: SettingsDep):
    event = await dodo_adapter.verify_event(settings, await request.body(), request.headers)

    def apply():
        with database.get_session() as db:
            try:
                dodo_adapter.apply_event(db, event, request.headers["webhook-id"])
            except (ValueError, KeyError, TypeError) as exc:
                raise HTTPException(400, "Invalid webhook data") from exc

    await run_in_threadpool(apply)
    return {"received": True}
