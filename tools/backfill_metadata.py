"""Resumable metadata-first arXiv ingestion and indexing CLI."""

import argparse
import asyncio
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from src.config import Settings, get_settings
from src.db.factory import make_database
from src.services.arxiv.client import ArxivClient
from src.services.embeddings.factory import make_embeddings_service
from src.services.indexing.hybrid_indexer import HybridIndexingService
from src.services.indexing.text_chunker import TextChunker
from src.services.metadata_fetcher import MetadataFetcher
from src.services.metadata_indexing import MetadataIndexingService
from src.services.opensearch.factory import make_opensearch_client_fresh
from src.services.pdf_parser.parser import PDFParserService
from src.respositories.paper import PaperRepository

logger = logging.getLogger(__name__)
DEFAULT_CATEGORIES = ["cs.AI", "cs.LG", "cs.CL", "cs.CV", "stat.ML"]
MAX_BATCH_SIZE = 500
DATE_PATTERN = re.compile(r"^\d{8}$")


def _validate_date(value: str | None) -> str | None:
    if value is None:
        return None
    if not DATE_PATTERN.fullmatch(value):
        raise ValueError(f"Invalid date {value!r}; expected YYYYMMDD")
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError as exc:
        raise ValueError(f"Invalid date {value!r}; expected a calendar date in YYYYMMDD format") from exc
    return value


def _read_checkpoint(path: Path, categories: list[str], from_date: str | None, to_date: str | None) -> dict[str, Any]:
    if not path.exists():
        return {
            "version": 1,
            "categories": categories,
            "from_date": from_date,
            "to_date": to_date,
            "next_start": 0,
            "papers_processed": 0,
            "status": "running",
        }

    try:
        checkpoint = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read checkpoint file {path}: {exc}") from exc
    if not isinstance(checkpoint, dict):
        raise ValueError("Checkpoint file must contain a JSON object")
    expected = {"version": 1, "categories": categories, "from_date": from_date, "to_date": to_date}
    if any(checkpoint.get(key) != value for key, value in expected.items()):
        raise ValueError("Checkpoint categories or date range differ from this run; use a different checkpoint file")
    if checkpoint.get("status") not in {"running", "limit_reached", "complete"}:
        raise ValueError("Checkpoint has an unsupported status")
    if (
        not isinstance(checkpoint.get("next_start"), int)
        or checkpoint["next_start"] < 0
        or not isinstance(checkpoint.get("papers_processed"), int)
        or checkpoint["papers_processed"] < 0
    ):
        raise ValueError("Checkpoint pagination counters must be non-negative integers")
    return checkpoint


def _write_checkpoint(path: Path, checkpoint: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(path.name + ".tmp")
    temporary_path.write_text(json.dumps(checkpoint, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary_path, path)


def _paper_data(paper: Any) -> dict[str, Any]:
    return {
        "id": str(paper.id),
        "arxiv_id": paper.arxiv_id,
        "title": paper.title,
        "authors": list(paper.authors or []),
        "abstract": paper.abstract,
        "categories": list(paper.categories or []),
        "published_date": paper.published_date,
        "pdf_url": paper.pdf_url,
        "raw_text": paper.raw_text,
        "sections": paper.sections,
    }


async def run_metadata_backfill(
    *,
    metadata_fetcher: MetadataFetcher,
    database: Any,
    metadata_indexer: MetadataIndexingService,
    hybrid_indexer: HybridIndexingService,
    categories: list[str],
    from_date: str | None,
    to_date: str | None,
    batch_size: int,
    checkpoint_file: Path,
    max_papers: int | None = None,
) -> dict[str, Any]:
    """Fetch, persist and index bounded batches, checkpointing only complete batches."""
    if not categories or any(not category for category in categories):
        raise ValueError("At least one non-empty arXiv category is required")
    if not 1 <= batch_size <= MAX_BATCH_SIZE:
        raise ValueError(f"batch_size must be between 1 and {MAX_BATCH_SIZE}")
    if max_papers is not None and max_papers < 1:
        raise ValueError("max_papers must be greater than zero")
    from_date = _validate_date(from_date)
    to_date = _validate_date(to_date)
    if from_date and to_date and from_date > to_date:
        raise ValueError("from_date must be on or before to_date")

    checkpoint = _read_checkpoint(checkpoint_file, categories, from_date, to_date)
    if checkpoint["status"] == "complete":
        return checkpoint

    while max_papers is None or checkpoint["papers_processed"] < max_papers:
        requested = batch_size
        if max_papers is not None:
            requested = min(requested, max_papers - checkpoint["papers_processed"])

        with database.get_session() as session:
            result = await metadata_fetcher.fetch_and_process_papers(
                max_results=requested,
                from_date=from_date,
                to_date=to_date,
                process_pdfs=False,
                store_to_db=True,
                db_session=session,
                categories=categories,
                start=checkpoint["next_start"],
            )
            arxiv_ids = list(dict.fromkeys(result.get("arxiv_ids", [])))
            if result.get("errors"):
                raise RuntimeError(f"Metadata fetch failed: {result['errors']}")
            if result.get("papers_fetched", 0) != result.get("papers_stored", 0):
                raise RuntimeError(
                    "Metadata persistence was incomplete "
                    f"({result.get('papers_stored', 0)}/{result.get('papers_fetched', 0)} papers stored)"
                )
            if not arxiv_ids:
                checkpoint["status"] = "complete"
                _write_checkpoint(checkpoint_file, checkpoint)
                break

            papers = PaperRepository(session).get_by_arxiv_ids(arxiv_ids)
            papers_by_id = {paper.arxiv_id: paper for paper in papers}
            if set(papers_by_id) != set(arxiv_ids):
                raise RuntimeError("One or more fetched papers could not be loaded from PostgreSQL")
            paper_records = [_paper_data(papers_by_id[arxiv_id]) for arxiv_id in arxiv_ids]

        metadata_result = metadata_indexer.index_batch(paper_records)
        if metadata_result.get("failed", 0) or metadata_result.get("success", 0) != len(paper_records):
            raise RuntimeError(f"Metadata index batch failed: {metadata_result}")

        chunk_result = await hybrid_indexer.index_papers_batch(paper_records)
        if chunk_result.get("total_errors", 0):
            raise RuntimeError(f"Chunk indexing batch failed: {chunk_result}")

        checkpoint["papers_processed"] += len(arxiv_ids)
        checkpoint["next_start"] += result["papers_fetched"]
        checkpoint["status"] = (
            "complete"
            if result["papers_fetched"] < requested
            else "running"
        )
        _write_checkpoint(checkpoint_file, checkpoint)
        logger.info(
            "Backfilled %d papers (next arXiv offset %d)",
            checkpoint["papers_processed"],
            checkpoint["next_start"],
        )

        if checkpoint["status"] == "complete":
            break

    if checkpoint["status"] != "complete" and max_papers is not None:
        checkpoint["status"] = "limit_reached"
        _write_checkpoint(checkpoint_file, checkpoint)
    return checkpoint


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Resumable metadata-first arXiv corpus backfill")
    parser.add_argument("--categories", default=",".join(DEFAULT_CATEGORIES), help="Comma-separated arXiv categories")
    parser.add_argument("--from-date", help="Inclusive submitted date (YYYYMMDD)")
    parser.add_argument("--to-date", help="Inclusive submitted date (YYYYMMDD)")
    parser.add_argument("--max-papers", type=int, help="Maximum papers across this run and resumed runs")
    parser.add_argument("--batch-size", type=int, default=100, help=f"Batch size (1-{MAX_BATCH_SIZE})")
    parser.add_argument(
        "--checkpoint-file",
        type=Path,
        default=Path(".data/metadata_backfill_checkpoint.json"),
        help="Progress checkpoint path",
    )
    args = parser.parse_args(argv)
    args.categories = list(dict.fromkeys(category.strip() for category in args.categories.split(",") if category.strip()))
    if not args.categories:
        parser.error("--categories must include at least one category")
    if not 1 <= args.batch_size <= MAX_BATCH_SIZE:
        parser.error(f"--batch-size must be between 1 and {MAX_BATCH_SIZE}")
    if args.max_papers is not None and args.max_papers < 1:
        parser.error("--max-papers must be greater than zero")
    try:
        args.from_date = _validate_date(args.from_date)
        args.to_date = _validate_date(args.to_date)
        if args.from_date and args.to_date and args.from_date > args.to_date:
            parser.error("--from-date must be on or before --to-date")
    except ValueError as exc:
        parser.error(str(exc))
    return args


async def _run_cli(args: argparse.Namespace, settings: Settings) -> dict[str, Any]:
    database = make_database(settings)
    try:
        opensearch = make_opensearch_client_fresh(settings)
        opensearch.setup_indices(force=False)
        pdf_parser = PDFParserService(
            max_pages=settings.pdf_parser.max_pages,
            max_file_size_mb=settings.pdf_parser.max_file_size_mb,
            do_ocr=settings.pdf_parser.do_ocr,
            do_tables_structure=settings.pdf_parser.do_tables_structure,
        )
        fetcher = MetadataFetcher(ArxivClient(settings.arxiv), pdf_parser, settings=settings)
        metadata_indexer = MetadataIndexingService(opensearch, batch_size=args.batch_size)
        chunker = TextChunker(
            chunk_size=settings.chunking.chunk_size,
            overlap_size=settings.chunking.overlap_size,
            min_chunk_size=settings.chunking.min_chunk_size,
        )
        hybrid_indexer = HybridIndexingService(
            chunker,
            make_embeddings_service(settings),
            opensearch,
        )
        return await run_metadata_backfill(
            metadata_fetcher=fetcher,
            database=database,
            metadata_indexer=metadata_indexer,
            hybrid_indexer=hybrid_indexer,
            categories=args.categories,
            from_date=args.from_date,
            to_date=args.to_date,
            max_papers=args.max_papers,
            batch_size=args.batch_size,
            checkpoint_file=args.checkpoint_file,
        )
    finally:
        database.teardown()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    args = _parse_args(argv)
    checkpoint = asyncio.run(_run_cli(args, get_settings()))
    print(json.dumps(checkpoint, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
