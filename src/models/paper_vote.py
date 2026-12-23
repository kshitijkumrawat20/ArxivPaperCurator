from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, String

from src.db.interfaces.postgresql import Base


class PaperVote(Base):
    __tablename__ = "paper_votes"
    user_id = Column(String(128), primary_key=True)
    arxiv_id = Column(String, ForeignKey("papers.arxiv_id", ondelete="CASCADE"), primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
