"""Persistence helpers for per-paper intelligence enrichment."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.paper import Paper
from src.models.paper_insight import PaperInsight
from src.schema.api.paper_insights import (
    BenchmarkInsight,
    stored_benchmarks,
    InsightSummary,
    TaskBenchmarkGroup,
    TaskBenchmarkResult,
    TasksSummaryResponse,
)

_NUMERIC_SCORE = re.compile(
    r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
)


class PaperInsightRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_arxiv_id(self, arxiv_id: str) -> PaperInsight | None:
        return (
            self.session.query(PaperInsight)
            .filter(PaperInsight.arxiv_id == arxiv_id)
            .one_or_none()
        )

    def save(self, arxiv_id: str, insights: dict[str, Any], *, commit: bool = True) -> PaperInsight:
        record = self.get_by_arxiv_id(arxiv_id)
        if record is None:
            record = PaperInsight(arxiv_id=arxiv_id)
        for field in (
            "triage",
            "code_repositories",
            "benchmarks",
            "reproducibility_specs",
            "key_equations",
            "methods",
            "huggingface_links",
        ):
            default = [] if field in {"methods", "huggingface_links"} else None
            setattr(record, field, insights.get(field, default))
        self.session.add(record)
        if commit:
            self.session.commit()
            self.session.refresh(record)
        else:
            self.session.flush()
        return record

    def get_summaries_by_arxiv_ids(
        self, arxiv_ids: list[str]
    ) -> dict[str, InsightSummary | None]:
        """Return cached card summaries with one left-join query for a page."""
        if not arxiv_ids:
            return {}
        statement = (
            select(
                Paper.arxiv_id,
                PaperInsight.triage,
                PaperInsight.code_repositories,
                PaperInsight.huggingface_links,
                PaperInsight.benchmarks,
                PaperInsight.methods,
            )
            .select_from(Paper)
            .outerjoin(PaperInsight, PaperInsight.arxiv_id == Paper.arxiv_id)
            .where(Paper.arxiv_id.in_(arxiv_ids))
        )
        summaries: dict[str, InsightSummary | None] = {}
        for row in self.session.execute(statement):
            (
                arxiv_id,
                triage,
                repositories,
                huggingface_links,
                benchmarks,
                methods,
            ) = row
            if all(
                value is None
                for value in (triage, repositories, huggingface_links, benchmarks, methods)
            ):
                summaries[arxiv_id] = None
                continue
            task_names = []
            seen_tasks = set()
            for benchmark in benchmarks or []:
                if not isinstance(benchmark, dict):
                    continue
                task_name = " ".join(str(benchmark.get("task") or "").split())
                normalized = task_name.casefold()
                if task_name and normalized not in seen_tasks:
                    task_names.append(task_name)
                    seen_tasks.add(normalized)
            summaries[arxiv_id] = InsightSummary(
                has_code=bool(repositories),
                top_repo=(
                    max(
                        repositories,
                        key=lambda repository: (
                            bool(repository.get("is_official")),
                            repository.get("stars") or 0,
                        ),
                    ).get("url")
                    if repositories
                    else None
                ),
                huggingface_count=len(huggingface_links or []),
                benchmarks_count=len(benchmarks or []),
                tldr_problem=(triage or {}).get("problem") or None,
                tasks=task_names,
                methods=methods or [],
            )
        return summaries

    def get_tasks_summary(self) -> TasksSummaryResponse:
        """Aggregate cached benchmark rows by case-insensitive task and dataset."""
        statement = (
            select(
                PaperInsight.benchmarks,
                Paper.arxiv_id,
                Paper.title,
                Paper.published_date,
            )
            .join(Paper, Paper.arxiv_id == PaperInsight.arxiv_id)
        )
        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for benchmarks, arxiv_id, title, published_date in self.session.execute(statement):
            for benchmark in stored_benchmarks(benchmarks):
                task_name = " ".join(benchmark.task.split())
                dataset_name = " ".join(benchmark.dataset.split())
                key = (task_name.casefold(), dataset_name.casefold())
                group = grouped.setdefault(
                    key,
                    {"task": task_name, "dataset": dataset_name, "results": []},
                )
                group["results"].append(
                    TaskBenchmarkResult(
                        arxiv_id=arxiv_id,
                        title=title,
                        published_date=published_date,
                        metric=benchmark.metric,
                        score=benchmark.score,
                        baseline_score=benchmark.baseline_score,
                        numeric_value=benchmark.numeric_value,
                        higher_is_better=benchmark.higher_is_better,
                    )
                )

        groups = []
        for group in grouped.values():
            group["results"].sort(key=_benchmark_result_sort_key)
            groups.append(TaskBenchmarkGroup(**group))
        groups.sort(key=lambda group: (group.task.casefold(), group.dataset.casefold()))
        return TasksSummaryResponse(total_groups=len(groups), groups=groups)


def _benchmark_result_sort_key(result: TaskBenchmarkResult) -> tuple[Any, ...]:
    numeric_value = result.numeric_value
    if numeric_value is None:
        match = _NUMERIC_SCORE.search(result.score.replace(",", ""))
        numeric_value = float(match.group()) if match else None
    if numeric_value is None:
        return (
            result.metric.casefold(),
            1,
            result.score.casefold(),
            result.title.casefold(),
        )
    ordered_value = -numeric_value if result.higher_is_better else numeric_value
    return (result.metric.casefold(), 0, ordered_value, result.title.casefold())
