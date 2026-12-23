import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from .common import get_cached_services

from src.config import get_settings
from src.respositories.paper import PaperRepository
from src.schema.arxiv.paper import ArxivPaper
from src.services.scheduled_ingestion import refresh_community_signals, weekday_plan, weekend_work

logger = logging.getLogger(__name__)


async def run_paper_ingestion_pipeline(
    target_date: str,
    process_pdfs: Optional[bool] = None,
    categories: Optional[list[str]] = None,
) -> dict:
    """Async wrapper for the paper ingestion pipeline.

    :param target_date: Date to fetch papers for (YYYYMMDD format)
    :param process_pdfs: Whether to download and process PDFs
    :returns: Dictionary with ingestion statistics
    """
    arxiv_client, _, database, metadata_fetcher, _ = get_cached_services()
    if process_pdfs is None:
        process_pdfs = arxiv_client.process_pdfs

    max_results = arxiv_client.max_results
    logger.info(f"Using default max_results from config: {max_results}")

    with database.get_session() as session:
        return await metadata_fetcher.fetch_and_process_papers(
            max_results=max_results,
            from_date=target_date,
            to_date=target_date,
            process_pdfs=process_pdfs,
            store_to_db=True,
            db_session=session,
            categories=categories,
        )


def run_day(context):
    run = context.get("dag_run")
    manual = getattr(run, "run_type", None) == "manual"
    instant = (context.get("logical_date") if manual else context.get("data_interval_end"))
    instant = instant or context.get("execution_date") or datetime.now(timezone.utc)
    return instant.astimezone(timezone.utc).date()


def ingestion_branch(**context):
    return "weekend_maintenance" if run_day(context).weekday() >= 5 else "setup_environment"


def refresh_daily_signals(**context):
    cfg = get_settings().ingestion
    if not cfg.signal_refresh_enabled:
        return None
    from src.db.factory import make_database
    database = make_database()
    try:
        with database.get_session() as session:
            return asyncio.run(refresh_community_signals(run_day(context), session, cfg.signal_lookback_days))
    finally:
        database.teardown()


async def curated_run(day, cfg, today_votes=None):
    client, _, database, fetcher, _ = get_cached_services()
    with database.get_session() as session:
        plan = await weekday_plan(day, session, client, cfg, today_votes)
        totals = {"papers_fetched": 0, "papers_stored": 0, "arxiv_ids": [], "errors": [], "curated": True}
        totals.update(tier1_selected=plan["tier1"], tier2_selected=len(plan["papers"]) - plan["tier1"])
        repository = PaperRepository(session)
        for raw in plan["papers"]:
            paper = ArxivPaper.model_validate(raw)
            existing = repository.get_by_arxiv_id_family(paper.arxiv_id)
            if existing:
                totals["arxiv_ids"].append(existing.arxiv_id)
                continue
            result = await fetcher.fetch_and_process_papers(selected_papers=[paper], db_session=session,
                                                           process_pdfs=client.process_pdfs)
            if result["papers_stored"] != 1:
                raise RuntimeError(f"Failed to store selected paper {paper.arxiv_id}")
            totals["arxiv_ids"].append(paper.arxiv_id)
            totals["errors"].extend(result["errors"])
            for key, value in result.items():
                if type(value) in (int, float):
                    totals[key] = totals.get(key, 0) + value
        return totals


def weekend_maintenance(**context):
    cfg = get_settings().ingestion
    if not cfg.weekend_enabled:
        return {"disabled": True}
    from src.services.indexing.factory import make_hybrid_indexing_service
    from src.services.paper_preparation import PaperPreparationService
    client, parser, database, fetcher, search = get_cached_services()
    with database.get_session() as session:
        repair = None
        async def prepare(key):
            nonlocal repair
            if repair is None:
                repair = PaperPreparationService(PaperRepository(session), client, parser,
                                                 make_hybrid_indexing_service(), search)
            return await repair.prepare(key)
        result = asyncio.run(weekend_work(run_day(context), session, fetcher.insights_extractor, prepare, cfg))
        if result["failed"]:
            raise RuntimeError(f"Weekend maintenance incomplete: {result}")
        return result


def fetch_daily_papers(**context):
    day = run_day(context)
    cfg = get_settings().ingestion
    if cfg.curated_enabled:
        ti = context.get("ti")
        votes = ti.xcom_pull(task_ids="refresh_community_signals") if ti else None
        results = asyncio.run(curated_run(day, cfg, votes))
    else:
        results = asyncio.run(run_paper_ingestion_pipeline((day - timedelta(days=1)).strftime("%Y%m%d")))
    results["date"] = day.strftime("%Y%m%d")
    if ti := context.get("ti"):
        ti.xcom_push(key="fetch_results", value=results)
    return results
