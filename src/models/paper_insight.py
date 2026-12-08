"""Structured enrichment fields cached for an arXiv paper."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, JSON, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from src.db.interfaces.postgresql import Base


class PaperInsight(Base):
    __tablename__ = "paper_insights"
    __table_args__ = (UniqueConstraint("arxiv_id", name="uq_paper_insights_arxiv_id"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    arxiv_id = Column(String, nullable=False, index=True)
    triage = Column(JSON, nullable=True)
    code_repositories = Column(JSON, nullable=True)
    benchmarks = Column(JSON, nullable=True)
    reproducibility_specs = Column(JSON, nullable=True)
    key_equations = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
