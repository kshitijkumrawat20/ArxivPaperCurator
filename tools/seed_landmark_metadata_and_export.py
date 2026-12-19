"""Seed missing arXiv metadata and export pending PostgreSQL papers for Colab."""

import argparse
import asyncio
import gzip
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.config import get_settings
from src.exception import ArxivAPIException, PipelineException
from src.models.paper import Paper
from src.services.arxiv.client import ArxivClient
from tools.import_papers_json import filter_existing_records, infer_year, normalize_arxiv_id, parse_landmark_papers

logger = logging.getLogger(__name__)


def clean(value):
    return value.replace("\x00", "").strip() if isinstance(value, str) else ""


def strings(value):
    """Keep an unsplit legacy author string as one name, never individual characters."""
    items = value if isinstance(value, list) else [value]
    return [text for item in items if (text := clean(item))]


def utc(value):
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def metadata_row(record, paper):
    base = record["arxiv_id"]
    data = paper.model_dump() if paper else {}
    key = data.get("arxiv_id", base)
    try:
        published = utc(datetime.fromisoformat(clean(data.get("published_date") or record.get("published_date"))))
    except ValueError:
        # The manifest year is a ranking hint and can disagree with the submission month.
        published = datetime(infer_year(base), int(base[2:4]), 1, tzinfo=timezone.utc)
        logger.warning("Estimated publication month from arXiv ID %s", key)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return dict(
        id=uuid4(), arxiv_id=key, pdf_processed=False, created_at=now, updated_at=now,
        title=clean(data.get("title")) or clean(record.get("title")) or base,
        abstract=clean(data.get("abstract")) or clean(record.get("abstract")),
        authors=strings(data.get("authors")) or strings(record.get("authors")),
        categories=strings(data.get("categories")) or strings(record.get("categories") or record.get("category_hint")),
        published_date=published, pdf_url=clean(data.get("pdf_url")) or f"https://arxiv.org/pdf/{key}.pdf",
    )


async def fetch_batch(client, batch):
    ids = [r["arxiv_id"] for r in batch]
    try:
        papers = await client.fetch_paperts(id_list=ids, max_results=len(ids))
    except (ArxivAPIException, PipelineException) as exc:
        logger.warning("arXiv metadata request failed: %s", exc)
        papers = []
    fetched = {}
    for paper in papers:
        try:
            fetched[normalize_arxiv_id(paper.arxiv_id)] = paper
        except ValueError:
            logger.warning("Ignoring invalid arXiv response ID %r", paper.arxiv_id)
    missing = [key for key in ids if key not in fetched]
    if missing:
        logger.warning("Manifest fallback for arXiv IDs: %s", ", ".join(missing))
    return [metadata_row(r, fetched.get(r["arxiv_id"])) for r in batch]


def plan(session, records):
    ids = []
    pending = legacy = 0
    query = select(Paper.arxiv_id, Paper.authors, Paper.pdf_processed)
    for key, authors, processed in session.execute(query.execution_options(yield_per=500)):
        ids.append(key)
        legacy += isinstance(authors, str)
        pending += not processed
    print(f"PostgreSQL rows={len(ids)} pending={pending} string_authors={legacy} (left unchanged)")
    if records is None:  # Export-only has no input manifest.
        return []
    missing, existing = filter_existing_records(records, ids)
    print(f"Curated={len(records)} existing={len(existing)} missing={len(missing)} "
          f"projected_export={pending + len(missing)}")
    return missing


async def seed(session, settings, missing, batch_size, journal):
    client = ArxivClient(settings.arxiv.model_copy(update={
        "base_url": "https://export.arxiv.org/api/query",
        "rate_limit_delay": max(3.0, settings.arxiv.rate_limit_delay),
    }))
    new_ids = set()
    if journal:
        journal.seek(0)
        new_ids.update(UUID(line.strip()) for line in journal if line.strip())
    for start in range(0, len(missing), batch_size):
        batch = missing[start:start + batch_size]
        rows = await fetch_batch(client, batch)
        with session.begin():
            # Another importer may have added a different version during the API wait.
            rows, _ = filter_existing_records(rows, session.scalars(select(Paper.arxiv_id)))
            inserted = set()
            if rows:
                statement = insert(Paper.__table__).values(rows).on_conflict_do_nothing(index_elements=[Paper.arxiv_id])
                inserted = set(session.scalars(statement.returning(Paper.id)))
            if journal:
                # Flush before commit. A failed commit can only leave unused UUIDs.
                journal.writelines(f"{uid}\n" for uid in inserted)
                journal.flush()
                os.fsync(journal.fileno())
        new_ids.update(inserted)
        print(f"Fetched {start + len(batch)}/{len(missing)}, inserted={len(inserted)} this batch", flush=True)
    return new_ids


def export(session, new_ids, chunking, output):
    query = select(
        Paper.id, Paper.arxiv_id, Paper.title, Paper.abstract, Paper.authors,
        Paper.categories, Paper.published_date, Paper.pdf_url,
    ).where(Paper.pdf_processed.is_(False)).order_by(Paper.arxiv_id)
    temp = output.with_name(output.name + ".part")
    count = new = 0
    with gzip.open(temp, "wt", encoding="utf-8") as stream:
        for row in session.execute(query.execution_options(yield_per=100)).mappings():
            is_new = row["id"] in new_ids
            data = dict(row, id=str(row["id"]), authors=strings(row["authors"]), categories=strings(row["categories"]),
                        published_date=utc(row["published_date"]).isoformat(), chunking=chunking,
                        origin="new" if is_new else "existing_meta_only")
            stream.write(json.dumps(data, ensure_ascii=False) + "\n")
            count += 1
            new += is_new
    temp.replace(output)
    print(f"Exported={count} new={new} existing_meta_only={count - new} to {output}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=Path("data/arxiv_pdfs/landmark_papers.json"))
    parser.add_argument("--output", type=Path, default=Path("papers_to_parse.jsonl.gz"))
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--dry-run", action="store_true", help="Only inspect PostgreSQL counts, no HTTP or writes")
    stages = parser.add_mutually_exclusive_group()
    stages.add_argument("--seed-only", type=Path, metavar="IDS", help="Append inserted UUIDs to IDS and defer export")
    stages.add_argument("--export-only", type=Path, metavar="IDS", help="Export pending rows using the seed UUID file")
    args = parser.parse_args(argv)
    if not 1 <= args.batch_size <= 500:
        parser.error("--batch-size must be between 1 and 500")
    if not args.seed_only and args.output.resolve() == (args.export_only or args.file).resolve():
        parser.error("--output must not overwrite the input file")
    if args.export_only:
        with args.export_only.open(encoding="utf-8") as stream:
            new_ids = {UUID(line.strip()) for line in stream if line.strip()}
        records = None
    else:
        records = parse_landmark_papers(args.file)
    settings = get_settings()
    engine = create_engine(settings.postgres_database_url)
    try:
        with Session(engine) as session:
            with session.begin():
                missing = plan(session, records)
            if args.dry_run:
                print("Dry run complete. No arXiv requests or writes.")
                return
            if args.seed_only:
                with args.seed_only.open("a+", encoding="utf-8") as journal:
                    asyncio.run(seed(session, settings, missing, args.batch_size, journal))
                return
            if not args.export_only:
                new_ids = asyncio.run(seed(session, settings, missing, args.batch_size, None))
            export(session, new_ids, settings.chunking.model_dump(), args.output)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
