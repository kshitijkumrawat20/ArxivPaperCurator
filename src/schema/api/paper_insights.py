"""Validated API and LLM contracts for structured paper intelligence."""

from pydantic import BaseModel, Field, field_validator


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


class GeneratedPaperInsights(BaseModel):
    """Fields produced by the single structured LLM call."""

    triage: PaperTriage
    benchmarks: list[BenchmarkInsight] = Field(default_factory=list)
    reproducibility_specs: ReproducibilitySpecs = Field(default_factory=ReproducibilitySpecs)
    key_equations: list[KeyEquation] = Field(default_factory=list, max_length=5)

    @field_validator("triage", mode="before")
    @classmethod
    def normalize_missing_triage(cls, value):
        return {} if value is None else value

    @field_validator("benchmarks", "key_equations", mode="before")
    @classmethod
    def normalize_missing_lists(cls, value):
        return [] if value is None else value

    @field_validator("reproducibility_specs", mode="before")
    @classmethod
    def normalize_missing_reproducibility(cls, value):
        return {} if value is None else value


class PaperInsightsData(GeneratedPaperInsights):
    code_repositories: list[CodeRepositoryInsight] = Field(default_factory=list)

    @field_validator("code_repositories", mode="before")
    @classmethod
    def normalize_missing_repositories(cls, value):
        return [] if value is None else value


class PaperInsightsResponse(PaperInsightsData):
    arxiv_id: str
    created_at: str | None = None
    updated_at: str | None = None
