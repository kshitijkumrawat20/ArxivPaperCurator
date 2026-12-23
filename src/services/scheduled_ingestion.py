"""Metadata-only candidate selection for scheduled ingestion."""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from src.exception import ArxivAPIException, PipelineException
from src.models.paper import Paper
from src.models.paper_insight import PaperInsight
from src.models.scheduled_ingestion import DailyIngestionPlan, PaperCommunitySignal

logger = logging.getLogger(__name__)
CATEGORIES = ("cs.AI", "cs.LG", "cs.CL", "cs.CV")
SIGNALS = {"benchmark", "dataset", "evaluation", "training", "inference", "learning", "retrieval", "reasoning"}


def base_id(key):
    return re.sub(r"v\d+$", "", key.strip(), flags=re.I)


async def community_votes(day):
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get("https://huggingface.co/api/daily_papers",
                                    params={"date": day.isoformat(), "limit": 80})
        response.raise_for_status()
        feed = response.json()
    if not isinstance(feed, list):
        raise ValueError("Unexpected daily papers response")
    votes = {}
    for item in feed[:80]:
        paper = item.get("paper") if isinstance(item, dict) else None
        if not isinstance(paper, dict):
            continue
        key = paper.get("id")
        if isinstance(key, str) and re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", key):
            count = paper.get("upvotes", item.get("upvotes"))
            if type(count) is int and count >= 0:
                votes[base_id(key)] = count
            else:
                votes.setdefault(base_id(key), None)
    return votes


def stored_feed_ids(session, bases):
    """Read matching identifiers only. HF modern IDs have a 9- or 10-character base."""
    if not bases:
        return []
    prefixes = {key[:9] for key in bases}
    query = select(Paper.arxiv_id).where(func.substr(Paper.arxiv_id, 1, 9).in_(prefixes))
    return [key for key in session.scalars(query) if base_id(key) in bases]


def write_votes(session, rows):
    if rows:
        stmt = insert(PaperCommunitySignal).values(rows)
        session.execute(stmt.on_conflict_do_update(
            index_elements=[PaperCommunitySignal.arxiv_id],
            set_={name: getattr(stmt.excluded, name) for name in ("hf_upvotes", "observed_on", "last_synced_at")},
        ))


def feed_delay(response):
    value = response.headers.get("Retry-After", "")
    try:
        return max(1, int(value))
    except ValueError:
        try:
            return max(1, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 5 if response.status_code == 429 else 1


async def refresh_community_signals(day, session, days):
    """Refresh stored families only. Return today's feed for weekday selection."""
    today, observations = {}, {}
    delay = 1
    for offset in range(days):
        feed_day = day - timedelta(days=offset)
        if offset:
            await asyncio.sleep(delay)
        delay = 1
        try:
            votes = await community_votes(feed_day)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Community refresh skipped %s: %s", feed_day, exc)
            if isinstance(exc, httpx.HTTPStatusError):
                delay = feed_delay(exc.response)
                if delay > 30:
                    logger.warning("Deferring remaining feeds after Retry-After of %.0fs", delay)
                    break
            continue
        if offset == 0:
            today = votes
        synced = datetime.now(timezone.utc)
        for key, count in votes.items():
            if count is not None:
                observations.setdefault(key, dict(hf_upvotes=count, observed_on=feed_day, last_synced_at=synced))
    rows = [dict(arxiv_id=key, **observations[base_id(key)]) for key in stored_feed_ids(session, observations)]
    write_votes(session, rows)
    session.commit()
    logger.info("Refreshed community signals for %d stored papers", len(rows))
    return today


def words(title):
    return set(re.findall(r"[a-z0-9]{3,}", title.lower()))


def select_papers(curated, pool, votes, existing, recent_titles, cfg):
    seen = set(existing)
    chosen = []
    references = [words(title) for title in recent_titles]
    ordered = sorted(curated, key=lambda p: (-(votes.get(base_id(p.arxiv_id)) or 0), p.arxiv_id))
    for paper in ordered:
        key = base_id(paper.arxiv_id)
        if len(chosen) >= min(cfg.tier1_target, cfg.daily_cap):
            break
        if key in votes and key not in seen:
            chosen.append(paper)
            seen.add(key)
            references.append(words(paper.title))
    tier1 = len(chosen)
    target = min(cfg.daily_cap, cfg.tier1_target + cfg.tier2_target)
    if tier1 < min(cfg.tier1_target, target):
        logger.info("Tier 1 selected %s papers; topping up from arXiv toward %s", tier1, target)
    candidates = [(p, words(p.title)) for p in pool if base_id(p.arxiv_id) not in seen]
    def priority(item):
        paper, tokens = item
        overlap = max((len(tokens & ref) / max(1, len(tokens | ref)) for ref in references), default=0)
        relevance = len(tokens & SIGNALS) + len(set(paper.categories) & set(CATEGORIES))
        return (-(relevance + 2 * (1 - overlap)), paper.arxiv_id)
    while candidates and len(chosen) < target:
        paper, tokens = min(candidates, key=priority)
        chosen.append(paper)
        references.append(tokens)
        candidates = [c for c in candidates if base_id(c[0].arxiv_id) != base_id(paper.arxiv_id)]
    return chosen, tier1


async def weekday_plan(day, session, client, cfg, today_votes=None):
    saved = session.get(DailyIngestionPlan, day)
    if saved:
        return saved.work
    votes, curated = {}, []
    if cfg.tier1_target:
        try:
            votes = today_votes if today_votes is not None else await community_votes(day)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Daily Papers unavailable (%s); using direct arXiv candidates", exc)
        known = {base_id(key) for key in stored_feed_ids(session, votes)}
        unknown = sorted(votes.keys() - known)
        if unknown:
            try:
                curated = await client.fetch_paperts(id_list=unknown, max_results=len(unknown))
            except (ArxivAPIException, PipelineException) as exc:
                logger.warning("Canonical enrichment unavailable (%s); using direct arXiv candidates", exc)
    pool = []
    if cfg.tier2_target:
        pool = await client.fetch_paperts(
            categories=list(CATEGORIES), from_date=(day - timedelta(days=7)).strftime("%Y%m%d"),
            to_date=day.strftime("%Y%m%d"), max_results=cfg.candidate_limit,
        )
    candidates = {base_id(p.arxiv_id) for p in [*curated, *pool]}
    existing = {base_id(key): key for key in session.scalars(select(Paper.arxiv_id).execution_options(yield_per=500))
                if base_id(key) in candidates or base_id(key) in votes}
    titles = session.scalars(select(Paper.title).order_by(Paper.created_at.desc(), Paper.arxiv_id).limit(64))
    selected, tier1 = select_papers(curated, pool, votes, existing, titles, cfg)
    canonical = {base_id(p.arxiv_id): p.arxiv_id for p in selected}
    if today_votes is None:  # Standalone selection also records today's existing matches.
        canonical.update(existing)
    synced = datetime.now(timezone.utc)
    write_votes(session, [dict(arxiv_id=canonical[key], hf_upvotes=count, observed_on=day, last_synced_at=synced)
                          for key, count in votes.items() if key in canonical and count is not None])
    work = {"papers": [p.model_dump() for p in selected], "tier1": tier1}
    session.add(DailyIngestionPlan(day=day, work=work))
    session.commit()
    return work


async def weekend_work(day, session, extractor, prepare, cfg):
    saved = session.get(DailyIngestionPlan, day)
    if saved is None:
        missing = ~select(PaperInsight.id).where(PaperInsight.arxiv_id == Paper.arxiv_id).exists()
        recent = session.scalars(select(DailyIngestionPlan.work).where(
            DailyIngestionPlan.day < day, DailyIngestionPlan.day >= day - timedelta(days=14)))
        attempted = {key for plan in recent for task in ("insights", "pending") for key in plan.get(task, [])}
        def keys(condition, cap):
            query = select(Paper.arxiv_id).where(condition).order_by(Paper.arxiv_id.in_(attempted), Paper.updated_at, Paper.arxiv_id).limit(cap)
            return list(session.scalars(query))
        work = {"insights": keys(Paper.pdf_processed.is_(True) & missing, cfg.weekend_insight_cap),
                "pending": keys(Paper.pdf_processed.is_(False), cfg.weekend_repair_cap)}
        saved = DailyIngestionPlan(day=day, work=work)
        session.add(saved)
        session.commit()
    from src.respositories.paper_insight import PaperInsightRepository
    repository = PaperInsightRepository(session)
    counts = {"insights": 0, "repairs": 0, "failed": 0}
    for key in saved.work["insights"]:
        if repository.get_by_arxiv_id(key):
            continue
        try:
            paper = session.scalar(select(Paper).where(Paper.arxiv_id == key))
            result = await extractor.extract(title=paper.title, abstract=paper.abstract,
                                             raw_text=paper.raw_text or "", sections=paper.sections or [])
            repository.save(key, result.model_dump(mode="json"))
            counts["insights"] += 1
        except Exception:
            session.rollback()
            counts["failed"] += 1
            logger.exception("Weekend insight failed for %s", key)
    for key in saved.work["pending"]:
        if key in saved.work.get("repaired", []):
            continue
        try:
            await prepare(key)
            saved.work = {**saved.work, "repaired": [*saved.work.get("repaired", []), key]}
            session.commit()
            counts["repairs"] += 1
        except Exception:
            session.rollback()
            counts["failed"] += 1
            logger.exception("Weekend preparation failed for %s", key)
    return counts
