"""One checkpoint per paper and named extraction run."""
from sqlalchemy import Column, Integer, String

from src.db.interfaces.postgresql import Base


class InsightBackfillItem(Base):
    __tablename__ = "insight_backfill_items"
    job = Column(String(240), primary_key=True)
    arxiv_id = Column(String, primary_key=True)
    attempts = Column(Integer, nullable=False, default=0)
    status = Column(String(12), nullable=False)
