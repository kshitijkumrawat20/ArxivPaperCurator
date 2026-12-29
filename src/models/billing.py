from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB

try:
    from sqlalchemy import Uuid
except ImportError:  # Airflow 2.x pins SQLAlchemy 1.4.
    from sqlalchemy.dialects.postgresql import UUID as _PG_UUID

    class Uuid(_PG_UUID):
        def __init__(self, as_uuid: bool = True, **kwargs):
            super().__init__(as_uuid=as_uuid, **kwargs)

from src.db.interfaces.postgresql import Base


def utcnow():
    return datetime.now(timezone.utc)


class CreditTransaction(Base):
    __tablename__ = "credit_transactions"
    __table_args__ = (
        CheckConstraint("balance_after >= 0"),
        Index("uq_credit_purchase_payment", "provider", "external_payment_id", unique=True,
              postgresql_where=text("tx_type = 'purchase'"), sqlite_where=text("tx_type = 'purchase'")),
    )

    id = Column(Uuid, primary_key=True, default=uuid4)
    user_id = Column(String(128), ForeignKey("user_profiles.user_id"), nullable=False, index=True)
    delta = Column(Integer, nullable=False)
    balance_after = Column(Integer, nullable=False)
    tx_type = Column(String(24), nullable=False)
    provider = Column(String(24), nullable=False, default="system")
    external_event_id = Column(String, unique=True)
    external_payment_id = Column(String, index=True)
    business_key = Column(String, unique=True)
    details = Column("metadata", JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class BillingCheckout(Base):
    __tablename__ = "billing_checkouts"

    id = Column(Uuid, primary_key=True, default=uuid4)
    user_id = Column(String(128), ForeignKey("user_profiles.user_id"), nullable=False, index=True)
    provider = Column(String(24), nullable=False)
    pack_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    credits_amount = Column(Integer, nullable=False)
    amount_cents = Column(Integer, nullable=False)
    currency = Column(String(3), nullable=False)
    provider_session_id = Column(String, unique=True)
    provider_payment_id = Column(String, unique=True)
    status = Column(String(24), nullable=False, default="pending")
    paid_amount = Column(Integer)
    paid_currency = Column(String(3))
    refunded_amount = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
