from datetime import datetime, timedelta, timezone

from sqlalchemy import Column, DateTime, Integer, String

from src.db.interfaces.postgresql import Base


class UserProfile(Base):
    __tablename__ = "user_profiles"

    user_id = Column(String(128), primary_key=True)
    email = Column(String, nullable=True)
    daily_credits_remaining = Column(Integer, nullable=False, default=10)
    credits_reset_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc) + timedelta(days=1),
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
