"""Import a curated JSON arXiv corpus with resumable, year-balanced scheduling."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

ARXIV_ID_RE = re.compile(r"^(?:arxiv:\s*)?(\d{4}\.\d{4,5})(?:v\d+)?$", re.IGNORECASE)


def normalize_arxiv_id(value: str) -> str:
    """Normalize an arXiv ID for deduplicated import and database lookup."""
    text = str(value).strip()
    match = ARXIV_ID_RE.match(text)
    if not match:
        raise ValueError(f"Invalid arXiv ID: {value!r}")
    return match.group(1)


def parse_landmark_papers(path: str | Path) -> list[dict]:
    """Load object or string entries, normalize IDs, and infer year from arXiv IDs."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Curated paper JSON must contain a JSON list")

    records: list[dict] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, str):
            arxiv_id = normalize_arxiv_id(item)
            record: dict = {"arxiv_id": arxiv_id, "title": "", "year": infer_year(arxiv_id), "signal_score": 0.0}
        elif isinstance(item, dict):
            if not item.get("arxiv_id"):
                raise ValueError("Paper objects must include arxiv_id")
            arxiv_id = normalize_arxiv_id(str(item["arxiv_id"]))
            try:
                year = int(item.get("year") or infer_year(arxiv_id))
            except (TypeError, ValueError):
                year = infer_year(arxiv_id)
            record = dict(item)
            record["arxiv_id"] = arxiv_id
            record["title"] = str(item.get("title") or "")
            record["year"] = year
            record["signal_score"] = float(item.get("signal_score") or 0.0)
        else:
            raise ValueError("Each curated paper entry must be a string or object")
        if arxiv_id in seen:
            continue
        seen.add(arxiv_id)
        records.append(record)
    return records


def infer_year(arxiv_id: str) -> int:
    match = re.match(r"^(\d{2})", arxiv_id)
    if not match:
        return 2010
    yy = int(match.group(1))
    if yy >= 90:
        return 1900 + yy
    return 2000 + yy


def year_balanced_order(records: Iterable[dict]) -> list[dict]:
    """Interleave years 2026 through 2010, highest signal first within each year."""
    grouped: dict[int, list[dict]] = defaultdict(list)
    for record in records:
        year = int(record.get("year") or infer_year(record["arxiv_id"]))
        grouped[year].append(record)

    for year_records in grouped.values():
        year_records.sort(
            key=lambda record: (
                -float(record.get("signal_score") or 0.0),
                record["arxiv_id"],
            )
        )

    ordered: list[dict] = []
    for cycle in range(120):
        changed = False
        for year in range(2026, 2009, -1):
            year_records = grouped.get(year, [])
            if cycle < len(year_records):
                ordered.append(year_records[cycle])
                changed = True
        if not changed:
            break
    return ordered


def select_records(records: list[dict], limit: int, year_balanced: bool) -> list[dict]:
    ordered = year_balanced_order(records) if year_balanced else records
    return ordered[:limit]


def filter_existing_records(
    records: Iterable[dict], existing_ids: Iterable[str], force: bool = False
) -> tuple[list[dict], list[dict]]:
    """Split selected records into missing and already-present entries."""
    normalized_existing = {_paper_base_id(value) for value in existing_ids}
    if force:
        return list(records), []
    missing: list[dict] = []
    skipped: list[dict] = []
    for record in records:
        arxiv_id = _paper_base_id(record["arxiv_id"])
        (skipped if arxiv_id in normalized_existing else missing).append(record)
    return missing, skipped


def _paper_base_id(arxiv_id: str) -> str:
    try:
        return normalize_arxiv_id(arxiv_id)
    except ValueError:
        return re.sub(r"v\d+$", "", str(arxiv_id).strip(), flags=re.IGNORECASE)


async def import_records(
    records: list[dict],
    batch_size: int,
    force: bool,
    skip_insights: bool = False,
    batch_delay: float = 4.0,
) -> dict:
    if not math.isfinite(batch_delay) or batch_delay < 0:
        raise ValueError("batch_delay must be finite and non-negative")
    from src.config import get_settings
    from src.db.factory import make_database
    from src.respositories.paper import PaperRepository
    from src.services.arxiv.factory import make_arxiv_client
    from src.services.indexing.factory import make_hybrid_indexing_service
    from src.services.metadata_fetcher import make_metadata_fetcher
    from src.services.metadata_indexing import MetadataIndexingService
    from src.services.pdf_parser.factory import make_pdf_parser_service

    settings = get_settings()
    database = make_database(settings)
    arxiv = make_arxiv_client()
    pdf_parser = make_pdf_parser_service()
    metadata_fetcher = make_metadata_fetcher(arxiv, pdf_parser, settings=settings)

    hybrid_indexer = make_hybrid_indexing_service(settings)
    opensearch = hybrid_indexer.opensearch_client

    imported = skipped = failed = 0
    try:
        with database.get_session() as session:
            repository = PaperRepository(session)
            if records:
                existing_records = repository.get_all(limit=10000)
                existing_ids = {_paper_base_id(paper.arxiv_id) for paper in existing_records}

            for start in range(0, len(records), batch_size):
                batch = records[start:start + batch_size]
                missing = [
                    record for record in batch
                    if force or record["arxiv_id"] not in existing_ids
                ]
                if not missing:
                    for record in batch:
                        print(f"[{start + batch.index(record) + 1}/{len(records)}] Skipped {record['arxiv_id']} (already imported)")
                        skipped += 1
                    continue

                missing_ids = [record["arxiv_id"] for record in missing]
                try:
                    results = await metadata_fetcher.fetch_and_process_papers(
                        max_results=len(missing_ids),
                        process_pdfs=True,
                        store_to_db=True,
                        db_session=session,
                        id_list=missing_ids,
                        generate_insights=not skip_insights,
                    )
                    fetched_ids = results.get("arxiv_ids", missing_ids)
                    stored = repository.get_by_arxiv_ids(list(dict.fromkeys([
                        *missing_ids,
                        *fetched_ids,
                    ])))
                    stored_by_base = {_paper_base_id(paper.arxiv_id): paper for paper in stored}

                    for record in missing:
                        arxiv_id = record["arxiv_id"]
                        paper = stored_by_base.get(arxiv_id)
                        if paper is None:
                            print(f"[{start + batch.index(record) + 1}/{len(records)}] Failed {arxiv_id} ({record.get('year', '')})")
                            failed += 1
                            continue
                        try:
                            paper_data = {
                                "id": str(paper.id),
                                "arxiv_id": paper.arxiv_id,
                                "title": paper.title,
                                "authors": paper.authors,
                                "abstract": paper.abstract,
                                "categories": paper.categories,
                                "published_date": paper.published_date,
                                "raw_text": paper.raw_text,
                                "sections": paper.sections,
                            }
                            index_stats = await hybrid_indexer.index_paper(paper_data)
                            metadata_stats = MetadataIndexingService(opensearch).index_paper(paper)
                        except Exception as exc:
                            failed += 1
                            print(
                                f"[{imported + skipped + failed}/{len(records)}] "
                                f"Failed {arxiv_id} ({record.get('year', 'unknown')}): "
                                f"{type(exc).__name__}"
                            )
                            continue
                        if index_stats["chunks_indexed"] > 0 and metadata_stats:
                            imported += 1
                            print(
                                f"[{imported + skipped + failed}/{len(records)}] "
                                f"Imported {arxiv_id} ({record.get('year', 'unknown')})"
                            )
                        else:
                            failed += 1
                            print(
                                f"[{imported + skipped + failed}/{len(records)}] "
                                f"Failed {arxiv_id} ({record.get('year', 'unknown')})"
                            )

                except Exception as exc:
                    for record in missing:
                        failed += 1
                        print(
                            f"[{imported + skipped + failed}/{len(records)}] "
                            f"Failed {record['arxiv_id']} ({record.get('year', '')}): {type(exc).__name__}"
                        )
                existing_ids.update(arxiv_id for arxiv_id in missing_ids)
                if start + batch_size < len(records):
                    await asyncio.sleep(batch_delay)
    finally:
        await hybrid_indexer.embeddings_client.close()
        database.teardown()

    return {"imported": imported, "skipped": skipped, "failed": failed}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Import curated landmark arXiv papers")
    parser.add_argument("--file", required=True, help="Path to curated JSON list")
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--batch-delay", type=float, default=4.0, help="Seconds to cool down between processed batches")
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--year-balanced", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--skip-insights",
        action="store_true",
        help="Skip LLM-based paper insights during import",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.batch_size < 1:
        raise SystemExit("--batch-size must be at least 1")
    if not math.isfinite(args.batch_delay) or args.batch_delay < 0:
        raise SystemExit("--batch-delay must be finite and non-negative")
    if args.limit < 0:
        raise SystemExit("--limit must be non-negative")

    records = parse_landmark_papers(args.file)
    selected = select_records(records, args.limit, args.year_balanced)
    print(f"Preparing {len(selected)} curated papers")
    summary = asyncio.run(
        import_records(
            selected,
            args.batch_size,
            args.force,
            skip_insights=args.skip_insights,
            batch_delay=args.batch_delay,
        )
    )
    print(
        "Import complete: "
        f"{summary['imported']} imported, "
        f"{summary['skipped']} skipped, "
        f"{summary['failed']} failed"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
