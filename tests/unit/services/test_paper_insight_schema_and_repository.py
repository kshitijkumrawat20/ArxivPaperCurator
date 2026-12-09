from datetime import datetime, timezone

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session

from src.db.interfaces.postgresql import PostgresSQLDatabase
from src.models.paper import Paper
from src.models.paper_insight import PaperInsight
from src.respositories.paper_insight import PaperInsightRepository
from src.schema.database.config import PostgresSQLSettings


def test_paper_insight_column_upgrade_is_idempotent_for_sqlite():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE paper_insights "
                "(id TEXT PRIMARY KEY, arxiv_id VARCHAR NOT NULL)"
            )
        )

    database = PostgresSQLDatabase(PostgresSQLSettings(database_url="sqlite:///:memory:"))
    database.engine = engine
    try:
        database._ensure_paper_insight_columns()
        database._ensure_paper_insight_columns()
        columns = {
            column["name"]: column
            for column in inspect(engine).get_columns("paper_insights")
        }

        assert {"methods", "huggingface_links"} <= columns.keys()
        assert columns["methods"]["nullable"] is False
        assert columns["huggingface_links"]["nullable"] is False
    finally:
        engine.dispose()


def _insert_paper(session: Session, arxiv_id: str, title: str) -> Paper:
    paper = Paper(
        arxiv_id=arxiv_id,
        title=title,
        authors=["A. Author"],
        abstract="An abstract",
        categories=["cs.AI"],
        published_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
        pdf_url=f"https://arxiv.org/pdf/{arxiv_id}",
    )
    session.add(paper)
    session.flush()
    return paper


def test_insight_summaries_use_one_left_join_for_a_page():
    engine = create_engine("sqlite:///:memory:")
    Base = Paper.__table__.metadata
    Base.create_all(engine, tables=[Paper.__table__, PaperInsight.__table__])
    statements = []

    @event.listens_for(engine, "before_cursor_execute")
    def capture_selects(_connection, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    try:
        with Session(engine) as session:
            _insert_paper(session, "2401.00001v1", "With insights")
            _insert_paper(session, "2401.00002v1", "Without insights")
            session.add(
                PaperInsight(
                    arxiv_id="2401.00001v1",
                    triage={"problem": "A challenge"},
                    code_repositories=[{"url": "https://github.com/acme/project"}],
                    huggingface_links=[{"url": "https://huggingface.co/acme/model"}],
                    benchmarks=[
                        {"task": "Question answering", "dataset": "SQuAD"},
                        {"task": "question  answering", "dataset": "SQuAD"},
                    ],
                    methods=["LoRA"],
                )
            )
            session.commit()
            statements.clear()

            summaries = PaperInsightRepository(session).get_summaries_by_arxiv_ids(
                ["2401.00001v1", "2401.00002v1"]
            )

        assert len(statements) == 1
        assert "LEFT OUTER JOIN paper_insights" in statements[0]
        assert summaries["2401.00001v1"].has_code is True
        assert summaries["2401.00001v1"].top_repo == "https://github.com/acme/project"
        assert summaries["2401.00001v1"].huggingface_count == 1
        assert summaries["2401.00001v1"].tasks == ["Question answering"]
        assert summaries["2401.00001v1"].methods == ["LoRA"]
        assert summaries["2401.00002v1"] is None
    finally:
        engine.dispose()


def test_task_summary_normalizes_groups_and_sorts_by_metric_direction():
    engine = create_engine("sqlite:///:memory:")
    Base = Paper.__table__.metadata
    Base.create_all(engine, tables=[Paper.__table__, PaperInsight.__table__])
    try:
        with Session(engine) as session:
            _insert_paper(session, "2401.00001v1", "Lower accuracy")
            _insert_paper(session, "2401.00002v1", "Higher accuracy")
            _insert_paper(session, "2401.00003v1", "Lower latency")
            _insert_paper(session, "2401.00004v1", "Higher latency")
            session.add_all(
                [
                    PaperInsight(
                        arxiv_id="2401.00001v1",
                        benchmarks=[
                            {
                                "task": " Image  Classification ",
                                "dataset": "ImageNet",
                                "metric": "Accuracy",
                                "score": "81.4%",
                                "numeric_value": 81.4,
                            }
                        ],
                    ),
                    PaperInsight(
                        arxiv_id="2401.00002v1",
                        benchmarks=[
                            {
                                "task": "image classification",
                                "dataset": " imagenet ",
                                "metric": "Accuracy",
                                "score": "90.0%",
                                "numeric_value": None,
                            }
                        ],
                    ),
                    PaperInsight(
                        arxiv_id="2401.00003v1",
                        benchmarks=[
                            {
                                "task": "Image Classification",
                                "dataset": "ImageNet",
                                "metric": "Latency",
                                "score": "10 ms",
                                "numeric_value": 10,
                                "higher_is_better": False,
                            }
                        ],
                    ),
                    PaperInsight(
                        arxiv_id="2401.00004v1",
                        benchmarks=[
                            {
                                "task": "image classification",
                                "dataset": "imagenet",
                                "metric": "Latency",
                                "score": "4 ms",
                                "numeric_value": 4,
                                "higher_is_better": False,
                            }
                        ],
                    ),
                ]
            )
            session.commit()

            summary = PaperInsightRepository(session).get_tasks_summary()

        assert summary.total_groups == 1
        group = summary.groups[0]
        assert group.task == "Image Classification"
        assert group.dataset == "ImageNet"
        assert [result.metric for result in group.results] == [
            "Accuracy",
            "Accuracy",
            "Latency",
            "Latency",
        ]
        assert [result.title for result in group.results] == [
            "Higher accuracy",
            "Lower accuracy",
            "Higher latency",
            "Lower latency",
        ]
    finally:
        engine.dispose()
