"""Transactional native votes and live metadata-only feed ranking."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import String, case, cast, delete, exists, func, or_, select, update

from src.models.paper import Paper
from src.models.paper_insight import PaperInsight
from src.models.paper_vote import PaperVote
from src.models.scheduled_ingestion import PaperCommunitySignal as Signal
from src.services.metadata_discovery import ARXIV_ID


def change_vote(db, key, user_id, desired=None):
    # Serialize all writers for this paper before reading the current user's vote.
    lock = (update(Paper).where(Paper.arxiv_id == key)
            .values(upvote_count=Paper.upvote_count, updated_at=Paper.updated_at)
            .returning(Paper.upvote_count))
    count = db.scalar(lock)
    if count is None:
        return None
    current = db.get(PaperVote, (user_id, key)) is not None
    target = not current if desired is None else desired
    if target != current:
        if target:
            db.add(PaperVote(user_id=user_id, arxiv_id=key))
        else:
            db.execute(delete(PaperVote).where(PaperVote.user_id == user_id, PaperVote.arxiv_id == key))
        delta = 1 if target else -1
        db.execute(update(Paper).where(Paper.arxiv_id == key).values(upvote_count=Paper.upvote_count + delta, updated_at=Paper.updated_at))
        count += delta
    db.commit()
    return {"upvote_count": count, "upvoted": target}


def vote_states(db, keys, user):
    if not keys:
        return {}
    voted = exists().where(PaperVote.user_id == (user.user_id if user else None),
                           PaperVote.arxiv_id == Paper.arxiv_id)
    query = select(Paper.arxiv_id, Paper.upvote_count, Signal.hf_upvotes, voted).outerjoin(
        Signal, Signal.arxiv_id == Paper.arxiv_id).where(Paper.arxiv_id.in_(keys))
    return {key: dict(upvote_count=count, external_score=external, upvoted=active)
            for key, count, external, active in db.execute(query)}


def preferences(db, user):
    if not user:
        return {}
    rows = db.scalars(select(Paper.categories).join(PaperVote, PaperVote.arxiv_id == Paper.arxiv_id)
                      .where(PaperVote.user_id == user.user_id).order_by(PaperVote.created_at.desc(),
                                                                       PaperVote.arxiv_id).limit(50))
    counts = Counter(category for categories in rows for category in set(categories or []))
    peak = max(counts.values(), default=1)
    return {category: count / peak for category, count in counts.items()}


def affinity(hit, prefs):
    return max((prefs.get(c, 0) for c in hit.get("categories", [])), default=0) if prefs else 0


def ranked_feed(db, ranking, window, query, categories, date_from, date_to, offset, size, now=None, *, with_code=False):
    now = now or datetime.now(timezone.utc)
    sqlite = db.get_bind().dialect.name == "sqlite"
    def decay(timestamp):
        days = (func.julianday(now) - func.julianday(timestamp) if sqlite else
                (func.extract("epoch", now) - func.extract("epoch", timestamp)) / 86400.0)
        return 1.0 / (1.0 + case((days > 0, days), else_=0) / 3.0)

    external = 0.2 * func.coalesce(Signal.hf_upvotes, 0)
    if ranking == "trending":
        native = select(func.sum(decay(PaperVote.created_at))).where(PaperVote.arxiv_id == Paper.arxiv_id).scalar_subquery()
        score = func.coalesce(native, 0) + external * decay(func.coalesce(Signal.observed_on, Paper.published_date))
    else:
        score = Paper.upvote_count + external
    fields = (Paper.arxiv_id, Paper.title, Paper.abstract, Paper.authors, Paper.categories, Paper.published_date, Paper.pdf_url)
    stmt = select(*fields).outerjoin(Signal, Signal.arxiv_id == Paper.arxiv_id)
    if with_code:
        stmt = stmt.join(PaperInsight, PaperInsight.arxiv_id == Paper.arxiv_id).where(
            PaperInsight.code_repositories[0].as_string().is_not(None))
    if ranking == "default":
        score = (case((Paper.title.ilike(query.strip()), 2), (Paper.title.contains(query.strip(), autoescape=True), 1),
                      else_=0) if query.strip() else Paper.published_date)
    if ranking == "top" and window == "week":
        stmt = stmt.where(Paper.published_date >= now - timedelta(days=7))
    if date_from:
        stmt = stmt.where(Paper.published_date >= date_from)
    if date_to:
        stmt = stmt.where(Paper.published_date < date_to + timedelta(days=1))
    if categories:
        elements = (func.json_each(Paper.categories) if sqlite else func.json_array_elements_text(Paper.categories))
        category = elements.table_valued("value").alias("cat")
        stmt = stmt.where(select(1).select_from(category).where(category.c.value.in_(categories)).exists())
    match = ARXIV_ID.fullmatch(query.strip())
    if match:
        base, version = match.groups()
        stmt = stmt.where(Paper.arxiv_id == base + version.lower() if version else
                          or_(Paper.arxiv_id == base, Paper.arxiv_id.startswith(base + "v")))
    else:
        for word in query.lower().split():
            stmt = stmt.where(or_(*(func.lower(field).contains(word, autoescape=True)
                                    for field in (Paper.title, Paper.abstract, cast(Paper.authors, String)))))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(score.desc(), Paper.published_date.desc(), Paper.arxiv_id).offset(offset).limit(size))
    return {"total": total, "hits": [dict(r._mapping, published_date=r.published_date.isoformat(),
                                           source_url=r.pdf_url) for r in rows]}
