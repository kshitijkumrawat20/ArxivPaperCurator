import gzip
import json
from datetime import datetime, timezone
from unittest.mock import DEFAULT, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.models.paper import Paper
from tools.bulk_import_parsed_papers import import_updates, preflight


def archive(path, *rows):
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")
    return path


def parsed(key="2110.13900v5"):
    return dict(
        paper_id=str(uuid4()), arxiv_id=key, parser_used="pymupdf", pdf_processed=True,
        raw_text="Paper\x00 text", section=[{"title": "Results", "content": "Body\x00"}],
        parser_metadata={"pages": 3, "notes": ["ok\x00"]},
    )


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Paper.__table__.create(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def insert(db, row):
    paper = Paper(
        id=UUID(row["paper_id"]), arxiv_id=row["arxiv_id"], title="Title", authors=["A"],
        abstract="Abstract", categories=["cs.AI"], published_date=datetime.now(timezone.utc),
        pdf_url="https://example.org", pdf_processed=False,
    )
    db.add(paper)
    db.commit()
    return paper


def test_dry_run_selects_only_then_import_is_idempotent_unless_forced(tmp_path, db):
    row = parsed()
    paper = insert(db, row)
    path = archive(tmp_path / "parsed.gz", row)
    calls = []
    event.listen(db.get_bind(), "before_cursor_execute", lambda conn, cur, sql, *args: calls.append(sql))
    event.listen(db, "after_commit", lambda session: calls.append("COMMIT"))
    stats = import_updates(db, path, dry_run=True)
    assert stats["would_update"] == 1 and stats["updated"] == 0
    assert calls and all(sql.startswith("SELECT") for sql in calls)
    assert import_updates(db, path)["updated"] == 1
    assert paper.pdf_processed and paper.raw_text == "Paper text"
    assert paper.sections == [{"title": "Results", "content": "Body"}]
    assert paper.parser_metadata == {"pages": 3, "notes": ["ok"]}
    assert paper.parser_used == "pymupdf"
    assert paper.updated_at == paper.pdf_processing_date and paper.updated_at.tzinfo is None
    assert paper.title == "Title" and paper.authors == ["A"]
    archive(path, dict(row, raw_text="Replacement"))
    assert import_updates(db, path)["skipped_processed"] == 1
    assert paper.raw_text == "Paper text"
    assert import_updates(db, path, force=True)["updated"] == 1
    assert paper.raw_text == "Replacement"


def test_exact_pair_required_even_for_fallback_and_force(tmp_path, db):
    first, second, third = parsed(), parsed("2303.18223"), parsed("1806.01261v3")
    papers = [insert(db, row) for row in (first, second, third)]
    fallback = dict(third, pdf_processed=False, raw_text=None, section=[], parser_metadata={"error": "scanned"})
    path = archive(tmp_path / "parsed.gz", dict(first, arxiv_id="2110.13900"),
                   dict(second, paper_id=str(uuid4())), fallback)
    stats = import_updates(db, path, force=True)
    assert stats["skipped_mismatch"] == 2 and stats["skipped_fallback"] == 1
    assert stats["updated"] == stats["failed"] == 0
    assert all(not p.pdf_processed and p.raw_text is None for p in papers)
    archive(path, dict(fallback, paper_id=str(uuid4())))
    assert import_updates(db, path, dry_run=True)["skipped_mismatch"] == 1


@pytest.mark.parametrize("force", [False, True])
def test_stale_fallback_reports_processed_in_preview_and_import(tmp_path, db, force, capsys):
    row = parsed()
    paper = insert(db, row)
    paper.pdf_processed = True
    paper.raw_text = "Newer full text"
    db.commit()
    fallback = dict(row, pdf_processed=False, raw_text=None, section=[], parser_metadata={"error": "scanned"})
    path = archive(tmp_path / "parsed.gz", fallback)
    for dry_run in (True, False):
        stats = import_updates(db, path, dry_run=dry_run, force=force)
        assert stats["skipped_processed"] == 1 and stats["skipped_fallback"] == 0
        assert stats["updated"] == 0 and row["arxiv_id"] in capsys.readouterr().err
    db.refresh(paper)
    assert paper.pdf_processed and paper.raw_text == "Newer full text"


def test_resume_skips_committed_batch_after_rollback(tmp_path, db):
    rows = [parsed(), parsed("2303.18223"), parsed("1806.01261v3")]
    papers = [insert(db, row) for row in rows]
    path = archive(tmp_path / "parsed.gz", *rows)
    with patch.object(db, "commit", wraps=db.commit, side_effect=[DEFAULT, SQLAlchemyError("commit failed")]):
        stats = import_updates(db, path, batch_size=2)
    assert stats["updated"] == 2 and stats["failed"] == 1
    assert [paper.pdf_processed for paper in papers] == [True, True, False]
    stats = import_updates(db, path, batch_size=2)
    assert stats["skipped_processed"] == 2 and stats["updated"] == 1


@pytest.mark.parametrize("bad", [
    {"paper_id": "not a UUID"}, {"arxiv_id": ""}, {"section": [{"title": "No content"}]},
    {"parser_metadata": "bad"}, {"parser_metadata": {"pages": float("nan")}},
    {"pdf_processed": "false"}, {"raw_text": "\x00"}, {"parser_used": ""},
])
def test_invalid_late_row_prevents_earlier_batch_write(db, tmp_path, bad):
    row = parsed()
    paper = insert(db, row)
    path = archive(tmp_path / "parsed.gz", row, dict(parsed("2303.18223"), **bad))
    stats = import_updates(db, path, batch_size=1)
    assert stats["failed"] == 1 and stats["updated"] == 0
    assert not paper.pdf_processed


def test_preflight_requires_unique_updates_and_complete_matching_chunks(tmp_path):
    row = parsed()
    path = archive(tmp_path / "parsed.gz", row, row)
    with pytest.raises(ValueError, match="Duplicate"):
        preflight(path)
    archive(path, row)
    chunks = archive(tmp_path / "chunks.gz")
    with pytest.raises(ValueError, match="Missing chunks"):
        preflight(path, chunks)
    chunk = dict(paper_id=row["paper_id"], arxiv_id=row["arxiv_id"], chunk_index=0, chunk_text="Body",
                 embedding_model="jina-embeddings-v3", embedding=[0.01] * 1024)
    archive(chunks, chunk, dict(chunk, chunk_index=1, paper_id=str(uuid4())))
    with pytest.raises(ValueError, match="does not match"):
        preflight(path, chunks)
    archive(chunks, chunk, dict(chunk, chunk_index=1))
    preflight(path, chunks)
