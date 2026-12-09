"""Validated API and LLM contracts for structured paper intelligence."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class PaperTriage(BaseModel):
    problem: str = ""
    core_delta: str = ""
    main_result: str = ""
    limitations: list[str] = Field(default_factory=list)

    @field_validator("problem", "core_delta", "main_result", mode="before")
    @classmethod
    def normalize_missing_text(cls, value):
        return "" if value is None else value

    @field_validator("limitations", mode="before")
    @classmethod
    def normalize_limitations(cls, value):
        return [] if value is None else value


class CodeRepositoryInsight(BaseModel):
    url: str
    owner: str
    repo: str
    is_official: bool = False
    stars: int | None = None
    language: str | None = None
    description: str | None = None


class BenchmarkInsight(BaseModel):
    task: str
    dataset: str
    metric: str
    score: str
    baseline_score: str | None = None
    numeric_value: float | None = None
    higher_is_better: bool = True

    @field_validator("higher_is_better", mode="before")
    @classmethod
    def normalize_higher_is_better(cls, value):
        return True if value is None else value

    @model_validator(mode="before")
    @classmethod
    def infer_lower_is_better_metrics(cls, value):
        if not isinstance(value, dict):
            return value
        metric = str(value.get("metric") or "").casefold()
        if any(
            direction in metric
            for direction in ("error", "loss", "latency", "wer", "perplexity")
        ):
            value = {**value, "higher_is_better": False}
        return value


class ReproducibilitySpecs(BaseModel):
    model_parameters: str | None = None
    datasets: list[str] = Field(default_factory=list)
    compute_hardware: str | None = None
    hyperparameters: dict[str, str] = Field(default_factory=dict)

    @field_validator("datasets", mode="before")
    @classmethod
    def normalize_missing_datasets(cls, value):
        return [] if value is None else value

    @field_validator("hyperparameters", mode="before")
    @classmethod
    def normalize_missing_hyperparameters(cls, value):
        return {} if value is None else value


class EquationSymbol(BaseModel):
    symbol: str
    meaning: str


class KeyEquation(BaseModel):
    latex: str
    name: str
    explanation: str
    symbols: list[EquationSymbol] = Field(default_factory=list)


class HuggingFaceLink(BaseModel):
    url: str
    type: Literal["model", "dataset", "space"]
    id: str


class GeneratedPaperInsights(BaseModel):
    """Fields produced by the single structured LLM call."""

    triage: PaperTriage
    methods: list[str] = Field(default_factory=list)
    benchmarks: list[BenchmarkInsight] = Field(default_factory=list)
    reproducibility_specs: ReproducibilitySpecs = Field(default_factory=ReproducibilitySpecs)
    key_equations: list[KeyEquation] = Field(default_factory=list, max_length=5)

    @field_validator("triage", mode="before")
    @classmethod
    def normalize_missing_triage(cls, value):
        return {} if value is None else value

    @field_validator("methods", "benchmarks", "key_equations", mode="before")
    @classmethod
    def normalize_missing_lists(cls, value):
        return [] if value is None else value

    @field_validator("reproducibility_specs", mode="before")
    @classmethod
    def normalize_missing_reproducibility(cls, value):
        return {} if value is None else value


class PaperInsightsData(GeneratedPaperInsights):
    code_repositories: list[CodeRepositoryInsight] = Field(default_factory=list)
    huggingface_links: list[HuggingFaceLink] = Field(default_factory=list)

    @field_validator("code_repositories", "huggingface_links", mode="before")
    @classmethod
    def normalize_missing_repositories(cls, value):
        return [] if value is None else value


class PaperInsightsResponse(PaperInsightsData):
    arxiv_id: str
    created_at: str | None = None
    updated_at: str | None = None


class InsightSummary(BaseModel):
    has_code: bool = False
    top_repo: str | None = None
    huggingface_count: int = 0
    benchmarks_count: int = 0
    tldr_problem: str | None = None
    tasks: list[str] = Field(default_factory=list)
    methods: list[str] = Field(default_factory=list)


class TaskBenchmarkResult(BaseModel):
    arxiv_id: str
    title: str
    published_date: datetime
    metric: str
    score: str
    baseline_score: str | None = None
    numeric_value: float | None = None
    higher_is_better: bool = True


class TaskBenchmarkGroup(BaseModel):
    task: str
    dataset: str
    results: list[TaskBenchmarkResult] = Field(default_factory=list)


class TasksSummaryResponse(BaseModel):
    total_groups: int
    groups: list[TaskBenchmarkGroup] = Field(default_factory=list)
