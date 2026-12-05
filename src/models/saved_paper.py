import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from src.db.interfaces.postgresql import Base


class SavedPaper(Base):
    __tablename__ = "saved_papers"
    __table_args__ = (UniqueConstraint("user_id", "arxiv_id", name="uq_saved_papers_user_arxiv"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(String(128), nullable=False, index=True)
    arxiv_id = Column(String, nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
