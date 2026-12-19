"""Validate Colab PDF results and update only the matching PostgreSQL papers."""

import argparse
import gzip
import json
import math
import sys
import zlib
from datetime import datetime, timezone
from itertools import batched
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.config import get_settings
from src.models.paper import Paper


def _clean(value):
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {_clean(key): _clean(item) for key, item in value.items()}
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Non-finite JSON number")
    return value


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def updates(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line, raw in enumerate(stream, 1):
            try:
                row = json.loads(raw)
                key, uid = row["arxiv_id"], UUID(row["paper_id"])
                if not _text(key) or key.strip() != key or "\x00" in key or str(uid) != row["paper_id"]:
                    raise ValueError("Invalid paper identity")
                # Only sanitize content. Never change either half of a database identity.
                for field in ("raw_text", "section", "parser_used", "parser_metadata"):
                    row[field] = _clean(row[field])
                row["paper_id"] = uid
                sections, metadata = row["section"], row["parser_metadata"]
                if not (isinstance(sections, list) and isinstance(metadata, dict) and _text(row["parser_used"])):
                    raise ValueError("Invalid parser fields")
                if row["pdf_processed"] is True:
                    if not _text(row["raw_text"]) or metadata.get("error"):
                        raise ValueError("Missing PDF text or parser error")
                    for section in sections:
                        if not (isinstance(section, dict) and _text(section.get("title")) and _text(section.get("content"))):
                            raise ValueError("Invalid section title or content")
                elif not (row["pdf_processed"] is False and row["raw_text"] is None
                          and not sections and _text(metadata.get("error"))):
                    raise ValueError("Invalid PDF fallback")
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid parsed update at line {line}: {exc}") from exc
            yield row


def preflight(path, chunks=None):
    """Read through gzip checksums and validate both streams before any database writes."""
    ids, uuids = {}, set()
    for row in updates(path):
        key, uid = row["arxiv_id"], row["paper_id"]
        if key in ids or uid in uuids:
            raise ValueError(f"Duplicate arXiv ID or UUID: {key}")
        ids[key] = str(uid)
        uuids.add(uid)
    if not ids:
        raise ValueError("Empty parsed update archive")
    if chunks is not None:
        from tools.bulk_import_embeddings import actions

        missing = set(ids)
        for action in actions(chunks, ""):
            doc = action["_source"]
            key = doc["arxiv_id"]
            if ids.get(key) != doc["paper_id"]:
                raise ValueError(f"Chunk {action['_id']} does not match the parsed archive")
            missing.discard(key)
        if missing:
            raise ValueError(f"Missing chunks for {len(missing)} papers, including {min(missing)}")


def import_updates(session, path, *, chunks=None, batch_size=25, dry_run=False, force=False):
    stats = dict(updated=0, skipped_mismatch=0, skipped_processed=0, skipped_fallback=0, failed=0)
    if dry_run:
        stats["would_update"] = 0
    papers = Paper.__table__
    try:
        preflight(path, chunks)
        for batch in batched(updates(path), batch_size):
            query = select(Paper.id, Paper.arxiv_id, Paper.pdf_processed).where(
                Paper.id.in_([row["paper_id"] for row in batch])
            )
            existing = {(uid, key): done for uid, key, done in session.execute(query)}
            changed = 0
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            for row in batch:
                uid, key = row["paper_id"], row["arxiv_id"]
                if (uid, key) not in existing:
                    stats["skipped_mismatch"] += 1
                    print(f"No matching paper: {uid} {key}", file=sys.stderr)
                    continue
                if existing[uid, key] and (not force or not row["pdf_processed"]):
                    stats["skipped_processed"] += 1
                    if not row["pdf_processed"]:
                        print(f"{key} already has full text. Do not import its fallback chunks.", file=sys.stderr)
                    continue
                if not row["pdf_processed"]:
                    stats["skipped_fallback"] += 1
                    continue
                if dry_run:
                    stats["would_update"] += 1
                    continue
                # Recheck both IDs and the processed guard atomically with the write.
                stmt = update(papers).where(papers.c.id == uid, papers.c.arxiv_id == key)
                if not force:
                    stmt = stmt.where(papers.c.pdf_processed.is_(False))
                result = session.execute(stmt.values(
                    raw_text=row["raw_text"], section=row["section"], parser_used=row["parser_used"],
                    parser_metadata=row["parser_metadata"], pdf_processed=True,
                    pdf_processing_date=now, updated_at=now,
                ))
                if result.rowcount != 1:
                    stats["skipped_mismatch"] += 1
                    print(f"Paper changed during import: {uid} {key}", file=sys.stderr)
                else:
                    changed += 1
            if changed:
                session.commit()
                stats["updated"] += changed
    except SQLAlchemyError as exc:
        session.rollback()
        stats["failed"] += 1
        print(f"Database error ({type(exc).__name__}). Rolled back current batch, stopping.", file=sys.stderr)
    except (EOFError, OSError, zlib.error, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        stats["failed"] += 1
        print(f"Archive validation failed: {exc}", file=sys.stderr)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=Path("parsed_papers_updates.jsonl.gz"))
    parser.add_argument("--chunks", type=Path, help="Check every paired chunk and paper identity before importing")
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--dry-run", action="store_true", help="Validate archives and check PostgreSQL with SELECT only")
    parser.add_argument("--force", action="store_true", help="Allow replacing already processed PDFs")
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    engine = create_engine(get_settings().postgres_database_url)
    if engine.dialect.name == "postgresql":
        engine.update_execution_options(schema_translate_map={None: "public"})
    try:
        with Session(engine) as session:
            stats = import_updates(session, args.file, chunks=args.chunks, batch_size=args.batch_size,
                                   dry_run=args.dry_run, force=args.force)
    finally:
        engine.dispose()
    print(" ".join(f"{name}={count}" for name, count in stats.items()))
    if stats["failed"] or stats["skipped_mismatch"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
