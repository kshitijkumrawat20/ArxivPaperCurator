"""Persistent progress for manually run historical metadata backfills."""

from datetime import date, datetime, timezone

from sqlalchemy import Column, Date, DateTime, Integer, JSON, String, Text

from src.db.interfaces.postgresql import Base


class HistoricalBackfillCheckpoint(Base):
    __tablename__ = "historical_backfill_checkpoints"

    job_id = Column(String(160), primary_key=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    categories = Column(JSON, nullable=False)
    window_days = Column(Integer, nullable=False)
    page_size = Column(Integer, nullable=False)
    current_window_start = Column(Date, nullable=False)
    current_window_end = Column(Date, nullable=False)
    next_offset = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False, default="pending")
    papers_fetched = Column(Integer, nullable=False, default=0)
    papers_stored = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class MetadataIndexSyncCheckpoint(Base):
    """Independent cursor for PostgreSQL-to-OpenSearch metadata synchronization."""

    __tablename__ = "metadata_index_sync_checkpoints"

    job_id = Column(String(160), primary_key=True)
    last_arxiv_id = Column(String, nullable=True)
    status = Column(String(16), nullable=False, default="pending")
    records_indexed = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
