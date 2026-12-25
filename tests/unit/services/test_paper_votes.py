from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from src.dependencies import AuthenticatedUser, get_db_session, get_optional_user
from src.models.paper import Paper
from src.models.paper_vote import PaperVote
from src.models.scheduled_ingestion import PaperCommunitySignal as Signal
from src.routers.paper import router
from src.schema.api.project_match import ProjectMatchRequest
from src.schema.api.research_radar import ResearchRadarRequest
from src.models.paper_insight import PaperInsight
from src.services.paper_votes import change_vote, ranked_feed, vote_states, preferences
from src.services.project_paper_match import ProjectPaperMatchService
from src.services.research_radar import ResearchRadarService

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
KEY = "1706.03762v7"


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'votes.db'}")
    for model in (Paper, PaperVote, Signal, PaperInsight):
        model.__table__.create(engine)
    with Session(engine) as db:
        for key, age, votes in [(KEY, 100, 100), ("2401.00001", 1, 30), ("2401.00002", 2, 0)]:
            published = NOW - timedelta(days=age)
            db.add(Paper(arxiv_id=key, title="Attention for retrieval", authors=["A"], abstract="paper",
                         categories=["cs.AI"], pdf_url="pdf", published_date=published))
            db.add(Signal(arxiv_id=key, hf_upvotes=votes, observed_on=published.date()))
        db.commit()
    yield engine
    engine.dispose()


def test_concurrent_desired_state_and_toggle(engine):
    def vote(user):
        with Session(engine) as db:
            return change_vote(db, KEY, user, True)
    with ThreadPoolExecutor(4) as workers:
        list(workers.map(vote, ["a", "b", "a", "b", "c"]))
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PaperVote)) == 3
        assert vote_states(db, [KEY], None)[KEY] == dict(upvoted=False, upvote_count=3, external_score=100)
        assert vote_states(db, [KEY], SimpleNamespace(user_id="a"))[KEY]["upvoted"]
        assert change_vote(db, KEY, "a") == {"upvoted": False, "upvote_count": 2}
        assert change_vote(db, KEY, "a", False)["upvote_count"] == 2
        assert db.scalar(select(func.count()).select_from(PaperVote)) == 2
        assert preferences(db, SimpleNamespace(user_id="b")) == {"cs.AI": 1}
        assert preferences(db, SimpleNamespace(user_id="absent")) == {}


def test_vote_route_requires_auth(engine):
    app = FastAPI()
    app.include_router(router)
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db_session] = session
    path = next(r.path for r in router.routes if r.name == "toggle_paper_vote")
    path = path.replace("{arxiv_id}", KEY)
    client = TestClient(app)
    assert client.post(path).status_code == 401
    app.dependency_overrides[get_optional_user] = lambda: AuthenticatedUser(user_id="a", email=None)
    assert client.post(path).json() == {"upvoted": True, "upvote_count": 1}
    assert client.get(path).json() == {"upvoted": True, "upvote_count": 1, "external_score": 100}
    assert client.post(path, params={"upvoted": True}).json()["upvote_count"] == 1
    assert client.post(path).json() == {"upvoted": False, "upvote_count": 0}
    assert client.post(path.replace(KEY, "absent")).status_code == 404


def test_live_rankings_week_window_and_filters(engine):
    with Session(engine) as db:
        def feed(rank, window="all", query="", cats=None, offset=0):
            return ranked_feed(db, rank, window, query, cats, None, None, offset, 1, NOW)
        assert feed("top")["hits"][0]["arxiv_id"] == KEY
        assert feed("trending")["hits"][0]["arxiv_id"] == "2401.00001"
        assert feed("top", "week")["total"] == 2
        assert feed("top", query="arXiv:1706.03762")["total"] == 1
        assert feed("top", query="attention", cats=["cs.AI"], offset=1)["hits"][0]["arxiv_id"] == "2401.00001"
        assert feed("top", cats=["cs.CL"])["total"] == 0
        db.get(Signal, KEY).observed_on = NOW.date()
        db.commit()
        assert feed("trending")["hits"][0]["arxiv_id"] == KEY


@pytest.mark.parametrize("service,method,request_type,params", [
    (ResearchRadarService, "search", ResearchRadarRequest, {"topics": ["retrieval"]}),
    (ProjectPaperMatchService, "match", ProjectMatchRequest, {"project_description": "Building a retrieval evaluation service."}),
])
def test_category_affinity_reranks_nearby_intent_matches(service, method, request_type, params):
    svc = service(MagicMock())
    hits = [dict(arxiv_id=str(i), title="Retrieval evaluation", abstract="Evaluation for retrieval",
                 categories=[cat], published_date="2026-12-22", score=1)
            for i, cat in enumerate(["cs.CL", "cs.AI", "cs.CV"])]
    svc.discovery = MagicMock()
    svc.discovery.search.return_value = {"total": 3, "hits": hits}
    run = getattr(svc, method)
    request = request_type(**params)
    assert [p.arxiv_id for p in run(request, {}).papers] == ["0", "1", "2"]
    assert [p.arxiv_id for p in run(request, {"cs.AI": 1}).papers] == ["1", "0", "2"]

def test_code_filter_and_top_score_precede_pagination(engine):
    with Session(engine) as db:
        db.add(PaperInsight(arxiv_id="2401.00002", code_repositories=[{"url": "https://github.com/a/b"}]))
        db.commit()
        change_vote(db, "2401.00002", "user", True)
        top = ranked_feed(db, "top", "all", "", [], None, None, 0, 1)
        assert top["hits"][0]["arxiv_id"] == KEY
        code = ranked_feed(db, "top", "all", "", [], None, None, 0, 1, with_code=True)
        assert code["total"] == 1 and code["hits"][0]["arxiv_id"] == "2401.00002"
