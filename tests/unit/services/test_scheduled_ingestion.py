from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from airflow.dags.arxiv_ingestion.fetching import ingestion_branch
from src.config import IngestionSettings
from src.models.paper import Paper
from src.models.paper_insight import PaperInsight
from src.models.scheduled_ingestion import DailyIngestionPlan, PaperCommunitySignal
from src.schema.arxiv.paper import ArxivPaper
from src.services import scheduled_ingestion as jobs


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    for model in (Paper, PaperInsight, DailyIngestionPlan, PaperCommunitySignal):
        model.__table__.create(engine)
    with Session(engine) as session:
        yield session


def candidate(i, title="Learning benchmark"):
    return ArxivPaper(arxiv_id=f"2412.{i:05}v2", title=title, abstract="Summary", authors=["Ada"],
                      categories=["cs.AI"], pdf_url="https://arxiv.org", published_date="2024-12-01")


def store(session, i, parsed):
    row = candidate(i).model_dump()
    row.update(arxiv_id=row["arxiv_id"][:-2]+"v1", published_date=datetime(2024, 12, 1),
               raw_text="Paper text" if parsed else None, pdf_processed=parsed)
    session.add(Paper(**row))
    session.commit()


@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.asyncio
async def test_weekday_selection_is_frozen_across_retries(session, monkeypatch, failure):
    store(session, 1, False)
    feed = AsyncMock(return_value={"2412.00001": 20, "2412.00002": 7})
    if failure:
        feed.side_effect = httpx.ReadTimeout("HF offline")
    monkeypatch.setattr(jobs, "community_votes", feed)
    client = AsyncMock()
    client.fetch_paperts.side_effect = lambda **kw: ([candidate(1), candidate(2)] if "id_list" in kw
                                                     else [candidate(i) for i in range(1, 12)])
    day = date(2026, 12, 22)
    cfg = IngestionSettings(tier1_target=3, tier2_target=3, daily_cap=5)
    plan = await jobs.weekday_plan(day, session, client, cfg)
    keys = [p["arxiv_id"] for p in plan["papers"]]
    assert len(set(keys)) == len(keys) == 5
    assert candidate(1).arxiv_id not in keys
    assert plan["tier1"] == (0 if failure else 1)
    if not failure:
        assert keys[0] == candidate(2).arxiv_id
        assert session.get(PaperCommunitySignal, candidate(2).arxiv_id).hf_upvotes == 7
        assert session.get(PaperCommunitySignal, "2412.00001v1").hf_upvotes == 20
    assert await jobs.weekday_plan(day, session, client, cfg) == plan
    feed.assert_awaited_once()


def test_ranking_rewards_novelty_and_is_independent_of_input_order():
    pool = [candidate(1, "learning benchmark"), candidate(2, "retrieval dataset"), candidate(3, "opinion")]
    cfg = IngestionSettings(tier1_target=0, tier2_target=2)
    for items in (pool, pool[::-1]):
        result, _ = jobs.select_papers([], items, {}, [], ["learning benchmark"], cfg)
        assert result == [pool[1], pool[0]]


@pytest.mark.parametrize(("day", "task"), [(18, "setup_environment"), (19, "weekend_maintenance"),
                                            (20, "weekend_maintenance"), (21, "setup_environment")])
def test_branch_uses_interval_end(day, task):
    assert ingestion_branch(data_interval_end=datetime(2026, 12, day, 6, tzinfo=timezone.utc)) == task


@pytest.mark.asyncio
async def test_weekend_caps_and_retry(session):
    for i in range(8):
        store(session, i, i < 4)
    extractor = SimpleNamespace(extract=AsyncMock(return_value=MagicMock(model_dump=lambda **kw: {})))
    prepare = AsyncMock()
    day = date(2026, 12, 19)
    cfg = IngestionSettings(weekend_insight_cap=2, weekend_repair_cap=1)
    assert await jobs.weekend_work(day, session, extractor, prepare, cfg) == dict(insights=2, repairs=1, failed=0)
    await jobs.weekend_work(day, session, extractor, prepare, cfg)
    assert prepare.await_count == 1 and extractor.extract.await_count == 2


def test_default_quotas_select_eighteen_highest_voted_and_twelve_direct():
    pool = [candidate(i) for i in range(48)]
    votes = {jobs.base_id(p.arxiv_id): i for i, p in enumerate(pool[:24])}
    papers, tier1 = jobs.select_papers(pool[:24], pool, votes, {}, [], IngestionSettings())
    assert tier1 == 18 and len(papers) == 30
    assert papers[:18] == pool[6:24][::-1]
    assert len({jobs.base_id(p.arxiv_id) for p in papers}) == 30


@pytest.mark.asyncio
async def test_daily_feed_reads_nested_votes_and_uses_scheduled_date(monkeypatch):
    response = MagicMock()
    response.json.return_value = [{"paper": {"id": "2412.00001v2", "upvotes": 0}},
                                  {"paper": {"id": "2412.00003"}, "upvotes": 17}, {}]
    client = AsyncMock()
    client.get.return_value = response
    context = MagicMock()
    context.__aenter__.return_value = client
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: context)
    assert await jobs.community_votes(date(2026, 12, 21)) == {"2412.00001": 0, "2412.00003": 17}
    assert client.get.await_args.kwargs["params"]["date"] == "2026-12-21"


@pytest.mark.asyncio
async def test_rolling_refresh_updates_only_stored_families_and_keeps_selection_separate(session, monkeypatch):
    from datetime import timedelta
    from sqlalchemy import select

    day = date(2026, 12, 23)
    for i in (1, 2, 3):
        store(session, i, True)
    # A previously curated paper has an old signal. A directly ingested paper has none.
    session.add(PaperCommunitySignal(arxiv_id="2412.00001v1", hf_upvotes=8, observed_on=day-timedelta(days=5)))
    session.commit()
    async def feed(feed_day):
        age = (day - feed_day).days
        if age == 2:
            raise httpx.ReadTimeout("one failed day")
        return {0: {"2412.00001": 27, "2412.00003": None}, 4: {"2412.00001": 8},
                5: {"2412.00002": 13, "2412.00009": 50}}.get(age, {})
    feeds = AsyncMock(side_effect=feed)
    monkeypatch.setattr(jobs, "community_votes", feeds)
    monkeypatch.setattr(jobs.asyncio, "sleep", AsyncMock())
    for _ in range(2):
        today = await jobs.refresh_community_signals(day, session, 7)
        assert today == {"2412.00001": 27, "2412.00003": None}
        signals = list(session.scalars(select(PaperCommunitySignal).order_by(PaperCommunitySignal.arxiv_id)))
        assert [(s.arxiv_id, s.hf_upvotes) for s in signals] == [("2412.00001v1", 27), ("2412.00002v1", 13)]
        assert all(s.last_synced_at for s in signals)
        assert signals[1].observed_on == day - timedelta(days=5)
    arxiv = AsyncMock()
    cfg = IngestionSettings(tier2_target=0)
    assert (await jobs.weekday_plan(day, session, arxiv, cfg, today))["papers"] == []
    arxiv.fetch_paperts.assert_not_awaited()
    assert feeds.await_count == 14


def test_weekend_signal_task_uses_only_database(session, monkeypatch):
    from contextlib import nullcontext
    from airflow.dags.arxiv_ingestion import fetching
    from src.db import factory

    store(session, 1, True)
    cfg = IngestionSettings(signal_lookback_days=1)
    monkeypatch.setattr(fetching, "get_settings", lambda: SimpleNamespace(ingestion=cfg))
    database = MagicMock()
    database.get_session.side_effect = lambda: nullcontext(session)
    monkeypatch.setattr(factory, "make_database", lambda: database)
    monkeypatch.setattr(jobs, "community_votes", AsyncMock(return_value={"2412.00001": 0}))
    services = MagicMock(side_effect=AssertionError("Signal refresh requested heavyweight services"))
    monkeypatch.setattr(fetching, "get_cached_services", services)
    ctx = {"data_interval_end": datetime(2026, 12, 19, 6, tzinfo=timezone.utc)}
    assert fetching.refresh_daily_signals(**ctx) == {"2412.00001": 0}
    assert fetching.ingestion_branch(**ctx) == "weekend_maintenance"
    assert session.get(PaperCommunitySignal, "2412.00001v1").hf_upvotes == 0
    services.assert_not_called()
    database.teardown.assert_called_once()


@pytest.mark.asyncio
async def test_refresh_honors_rate_limit_without_losing_prior_success(session, monkeypatch):
    store(session, 1, False)
    resp = httpx.Response(429, headers={"Retry-After": "120"}, request=httpx.Request("GET", "https://test"))
    error = httpx.HTTPStatusError("limited", request=resp.request, response=resp)
    feed = AsyncMock(side_effect=[{"2412.00001": 14}, error])
    monkeypatch.setattr(jobs, "community_votes", feed)
    monkeypatch.setattr(jobs.asyncio, "sleep", AsyncMock())
    await jobs.refresh_community_signals(date(2026, 12, 20), session, 7)
    assert feed.await_count == 2
    assert session.get(PaperCommunitySignal, "2412.00001v1").hf_upvotes == 14


def test_existing_signal_schema_upgrades_in_place():
    from sqlalchemy import text
    from src.db.interfaces.postgresql import PostgresSQLDatabase

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE paper_community_signals (arxiv_id VARCHAR PRIMARY KEY, "
                          "hf_upvotes INTEGER NOT NULL, observed_on DATE NOT NULL)"))
        conn.execute(text("INSERT INTO paper_community_signals VALUES ('2412.00001', 8, '2026-12-18')"))
    for _ in range(2):
        PostgresSQLDatabase._ensure_signal_sync_timestamp(SimpleNamespace(engine=engine))
    with Session(engine) as db:
        old = db.get(PaperCommunitySignal, "2412.00001")
        assert old.hf_upvotes == 8 and old.last_synced_at is None
