"""Frozen daily work lists and joinable community metadata."""
from sqlalchemy import Column, Date, DateTime, Integer, JSON, String

from src.db.interfaces.postgresql import Base


class DailyIngestionPlan(Base):
    __tablename__ = "daily_ingestion_plans"

    day = Column(Date, primary_key=True)
    work = Column(JSON, nullable=False)


class PaperCommunitySignal(Base):
    __tablename__ = "paper_community_signals"

    arxiv_id = Column(String, primary_key=True)
    hf_upvotes = Column(Integer, nullable=False)
    observed_on = Column(Date, nullable=False)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
