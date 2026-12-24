"""Backfill parsed paper insights. Reuse the same job ID to resume."""
import argparse
import asyncio
import json
import logging
import math
from contextlib import contextmanager

from sqlalchemy import and_, create_engine, func, inspect, literal, select, text
from sqlalchemy.orm import Session

from src.config import get_settings
from src.models.insight_backfill import InsightBackfillItem as Item
from src.models.paper import Paper
from src.models.paper_insight import PaperInsight
from src.respositories.paper_insight import PaperInsightRepository
from src.services.llm.factory import make_llm_client
from src.services.paper_insights import PaperInsightsExtractor

logger = logging.getLogger(__name__)


async def run(engine, extractor, *, job, mode, limit, delay, dry_run):
    stats = dict(parsed=0, missing=0, empty_benchmarks=0, incomplete=0, eligible=0, attempted=0, saved=0, errors=0, tokens=0)
    checkpoints = not dry_run or inspect(engine).has_table(Item.__tablename__)
    status_column = Item.status if checkpoints else literal(None)
    query = (select(Paper.arxiv_id, PaperInsight.id, PaperInsight.benchmarks, status_column)
             .outerjoin(PaperInsight, PaperInsight.arxiv_id == Paper.arxiv_id)
             .where(Paper.pdf_processed.is_(True)))
    if checkpoints:
        query = query.outerjoin(Item, and_(Item.arxiv_id == Paper.arxiv_id, Item.job == job))
        query = query.order_by(func.coalesce(Item.attempts, 0))
    query = query.order_by(Paper.arxiv_id)
    selected = []
    with Session(engine) as reader:
        stats["total"] = reader.scalar(select(func.count()).select_from(Paper))
        for key, insight, benchmarks, status in reader.execute(query.execution_options(yield_per=50)):
            stats["parsed"] += 1
            missing = insight is None
            incomplete = not missing and (not benchmarks or any(
                not isinstance(b, dict) or not all(b.get(k) for k in ("dataset", "task", "metric", "score"))
                for b in benchmarks))
            stats["empty_benchmarks"] += not missing and not benchmarks
            stats["missing"] += missing
            stats["incomplete"] += incomplete
            if status == "done" or not (mode == "force" or (missing if mode == "missing" else incomplete)):
                continue
            stats["eligible"] += 1
            if not dry_run and len(selected) < limit:
                selected.append(key)
    with Session(engine) as writer:
        for key in selected:
            if stats["attempted"]:
                await asyncio.sleep(delay)
            stats["attempted"] += 1
            extractor.last_usage = {}
            try:
                paper = writer.scalar(select(Paper).where(Paper.arxiv_id == key))
                # Release the database transaction during inference.
                inputs = dict(title=paper.title, abstract=paper.abstract or "", raw_text=paper.raw_text, sections=paper.sections)
                writer.rollback()
                if not (inputs["raw_text"] or inputs["sections"]):
                    raise ValueError("Parsed row has no PDF evidence")
                result = await extractor.extract(**inputs)
                PaperInsightRepository(writer).save(key, result.model_dump(mode="json"), commit=False)
                outcome = "done"
            except Exception as exc:
                writer.rollback()
                logger.warning("%s extraction failed (%s): %.240s", key, type(exc).__name__, exc)
                outcome = "failed"
            item = writer.get(Item, (job, key)) or Item(job=job, arxiv_id=key, attempts=0)
            item.attempts += 1
            item.status = outcome
            writer.add(item)
            try:
                writer.commit()
            except Exception:
                writer.rollback()
                logger.exception("Could not commit insight/checkpoint for %s", key)
                outcome = "failed"
            stats["tokens"] += (getattr(extractor, "last_usage", {}) or {}).get("total_tokens", 0)
            stats["saved" if outcome == "done" else "errors"] += 1
            logger.info("%s %s (%d/%d)", key, outcome, stats["attempted"], limit)
    return stats


@contextmanager
def job_lock(engine, job, dry_run):
    if dry_run or engine.dialect.name != "postgresql":
        yield
        return
    # A dedicated connection keeps the session lock without holding a transaction during inference.
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        params = {"job": job}
        if not conn.scalar(text("SELECT pg_try_advisory_lock(hashtextextended(:job, 0))"), params):
            raise RuntimeError("This backfill job is already running")
        try:
            yield
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(hashtextextended(:job, 0))"), params)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--mode", choices=("missing", "incomplete", "force"), default="missing")
    parser.add_argument("--delay", type=float, default=3.0)
    parser.add_argument("--job-id", default="insights-v2", help="Choose a fresh ID for intentional regeneration")
    args = parser.parse_args()
    if args.limit < 1 or not math.isfinite(args.delay) or args.delay < 0 or not 1 <= len(args.job_id) <= 80:
        parser.error("Supply a positive limit, finite nonnegative delay and a job ID of 1-80 characters")
    settings = get_settings()
    extractor = None if args.dry_run else PaperInsightsExtractor(
        make_llm_client(), model=settings.insight_model, github_enrichment=False,
        generation_timeout_seconds=settings.deep_dive.generation_timeout_seconds)
    engine = create_engine(settings.postgres_database_url)
    try:
        job = f"{args.job_id}:{args.mode}:{settings.llm_provider}:{settings.insight_model}"
        with job_lock(engine, job, args.dry_run):
            stats = asyncio.run(run(engine, extractor, job=job, mode=args.mode, limit=args.limit,
                                    delay=args.delay, dry_run=args.dry_run))
        print(json.dumps(stats))
        return int(bool(stats["errors"]))
    finally:
        engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
