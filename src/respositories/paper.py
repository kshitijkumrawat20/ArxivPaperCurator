#CRUD/upsert on Paper.

import re
from typing import List, Optional
from uuid import UUID

from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from src.models.paper import Paper
from src.schema.arxiv.paper import PaperCreate


class PaperRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, paper: PaperCreate) -> Paper:
        db_paper = Paper(**paper.model_dump())
        self.session.add(db_paper)
        self.session.commit()
        self.session.refresh(db_paper)
        return db_paper

    def get_by_arxiv_id(self, arxiv_id: str) -> Optional[Paper]:
        stmt = select(Paper).where(Paper.arxiv_id == arxiv_id)
        return self.session.scalar(stmt) # what scaler does is it returns the first result of the query or None if no result is found. It is used here to fetch a single Paper object based on the provided arxiv_id.

    def get_by_arxiv_id_family(self, arxiv_id: str) -> Optional[Paper]:
        """Find an exact ID or any version variant sharing the normalized base ID."""
        base = arxiv_id.strip()
        base = re.sub(r"v\d+$", "", base, flags=re.IGNORECASE)
        stmt = (
            select(Paper)
            .where(or_(Paper.arxiv_id == arxiv_id, Paper.arxiv_id == base, Paper.arxiv_id.like(f"{base}v%")))
            .order_by(Paper.updated_at.desc())
            .limit(1)
        )
        return self.session.scalar(stmt)

    def get_by_id(self, paper_id: UUID) -> Optional[Paper]:
        stmt = select(Paper).where(Paper.id == paper_id)
        return self.session.scalar(stmt)

    def get_all(self, limit: int = 100, offset: int = 0) -> List[Paper]:
        stmt = select(Paper).order_by(Paper.published_date.desc()).limit(limit).offset(offset)
        return self.session.scalars(stmt).all()

    def get_recent_papers(self, limit: int = 30) -> List[Paper]:
        """Return the most recently ingested papers for bounded index repair."""
        stmt = select(Paper).order_by(Paper.created_at.desc()).limit(limit)
        return list(self.session.scalars(stmt))

    def get_metadata_batch_after(self, arxiv_id: Optional[str], limit: int = 100) -> List[Paper]:
        """Read a bounded, stable keyset page without refetching records from arXiv."""
        stmt = select(Paper).order_by(Paper.arxiv_id.asc()).limit(limit)
        if arxiv_id is not None:
            stmt = stmt.where(Paper.arxiv_id > arxiv_id)
        return list(self.session.scalars(stmt))

    def get_by_arxiv_ids(self, arxiv_ids: list[str]) -> List[Paper]:
        if not arxiv_ids:
            return []
        stmt = select(Paper).where(Paper.arxiv_id.in_(arxiv_ids))
        return list(self.session.scalars(stmt))
        # return self.session.query(Paper).order_by(Paper.published_date.desc()).limit(limit).offset(offset).all()

    def get_count(self) -> int:
        stmt = select(func.count(Paper.id))
        return self.session.scalar(stmt)    
    
    def get_processed_papers(self, limit: int = 100, offset: int = 0) -> List[Paper]:
        stmt = (
            select(Paper).where(Paper.pdf_processed ==True).order_by(Paper.published_date.desc()).limit(limit).offset(offset)
        )
        return list(self.session.scalars(stmt))
    
    def get_unprocessed_papers(self, limit: int = 100, offset: int = 0) -> List[Paper]:
        """Get papers that haven't been processed for PDF content yet."""
        stmt = select(Paper).where(Paper.pdf_processed == False).order_by(Paper.published_date.desc()).limit(limit).offset(offset)
        return list(self.session.scalars(stmt))

    def get_papers_with_raw_text(self, limit: int = 100, offset: int = 0) -> List[Paper]:
        """Get papers that have raw text content stored."""
        stmt = select(Paper).where(Paper.raw_text != None).order_by(Paper.pdf_processing_date.desc()).limit(limit).offset(offset)
        return list(self.session.scalars(stmt))

    def get_processing_stats(self) -> dict:
        """Get statistics about PDF processing status."""
        total_papers = self.get_count()

        # Count processed papers
        processed_stmt = select(func.count(Paper.id)).where(Paper.pdf_processed == True)
        processed_papers = self.session.scalar(processed_stmt) or 0

        # Count papers with text
        text_stmt = select(func.count(Paper.id)).where(Paper.raw_text != None)
        papers_with_text = self.session.scalar(text_stmt) or 0

        return {
            "total_papers": total_papers,
            "processed_papers": processed_papers,
            "papers_with_text": papers_with_text,
            "processing_rate": (processed_papers / total_papers * 100) if total_papers > 0 else 0,
            "text_extraction_rate": (papers_with_text / processed_papers * 100) if processed_papers > 0 else 0,
        }
    def update(self, paper: Paper) -> Paper:
        self.session.add(paper)
        self.session.commit()
        self.session.refresh(paper)
        return paper

    def upsert(self, paper_create: PaperCreate) -> Paper:
        # Check if paper already exists
        existing_paper = self.get_by_arxiv_id(paper_create.arxiv_id)
        if existing_paper:
            # Update existing paper
            for key, value in paper_create.model_dump(exclude_unset=True).items():
                setattr(existing_paper, key, value)
            return self.update(existing_paper)
        else:
            # Create new paper
            return self.create(paper_create)
