"""Persistence helpers for per-paper intelligence enrichment."""

from typing import Any

from sqlalchemy.orm import Session

from src.models.paper_insight import PaperInsight


class PaperInsightRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_arxiv_id(self, arxiv_id: str) -> PaperInsight | None:
        return (
            self.session.query(PaperInsight)
            .filter(PaperInsight.arxiv_id == arxiv_id)
            .one_or_none()
        )

    def save(self, arxiv_id: str, insights: dict[str, Any]) -> PaperInsight:
        record = self.get_by_arxiv_id(arxiv_id)
        if record is None:
            record = PaperInsight(arxiv_id=arxiv_id)
        for field in (
            "triage",
            "code_repositories",
            "benchmarks",
            "reproducibility_specs",
            "key_equations",
        ):
            setattr(record, field, insights[field])
        self.session.add(record)
        self.session.commit()
        self.session.refresh(record)
        return record
