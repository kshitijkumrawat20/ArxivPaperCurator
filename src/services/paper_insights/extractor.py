"""Deterministic code-link discovery and structured paper insight generation."""

import asyncio
import json
import logging
import re
from typing import Any

import httpx
from pydantic import ValidationError

from src.schema.api.paper_insights import (
    BenchmarkInsight,
    CodeRepositoryInsight,
    GeneratedPaperInsights,
    HuggingFaceLink,
    PaperInsightsData,
)

from .benchmark_scores import ScoreEvidence

logger = logging.getLogger(__name__)

_REPOSITORY_URL = re.compile(
    r"(?<![\w.-])(?:https?://)?(?:www\.)?"
    r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"
    r"(?:/[^\s{}<>\"']*)?",
    re.IGNORECASE,
)
_HUGGINGFACE_URL = re.compile(
    r"(?<![\w.-])(?:https?://)?(?:www\.)?huggingface\.co/"
    r"(?:(datasets|spaces)/)?([A-Za-z0-9][A-Za-z0-9_.-]*)/"
    r"([A-Za-z0-9][A-Za-z0-9_.-]*)"
    r"(?:/[^\s{}<>\"']*)?",
    re.IGNORECASE,
)
_EQUATION_PATTERNS = (
    re.compile(r"\$\$(.+?)\$\$", re.DOTALL),
    re.compile(r"\\\[(.+?)\\\]", re.DOTALL),
    re.compile(r"\\begin\{(equation|align|gather|multline)\*?\}(.+?)\\end\{\1\*?\}", re.DOTALL),
    re.compile(r"\\\((.+?)\\\)", re.DOTALL),
)


def extract_code_repositories(text: str) -> list[CodeRepositoryInsight]:
    """Find canonical GitHub/Hugging Face repository links in paper text."""
    found: dict[str, CodeRepositoryInsight] = {}
    for match in _REPOSITORY_URL.finditer(text):
        owner, repo = match.groups()
        repo = repo.rstrip(".,;:!?)]}")
        repo = re.sub(r"\.git$", "", repo, flags=re.IGNORECASE)
        owner = owner.rstrip(".,;:!?)]}")
        if not owner or not repo or repo in {".", ".."}:
            continue
        url = f"https://github.com/{owner}/{repo}"
        if url in found:
            continue
        context = text[max(0, match.start() - 100):match.end() + 40]
        found[url] = CodeRepositoryInsight(
            url=url,
            owner=owner,
            repo=repo,
            is_official=bool(re.search(r"\bofficial\b", context, re.IGNORECASE)),
        )
    return list(found.values())


def extract_huggingface_links(text: str) -> list[HuggingFaceLink]:
    """Find canonical model, dataset, and Space links in paper text."""
    found: dict[str, HuggingFaceLink] = {}
    for match in _HUGGINGFACE_URL.finditer(text):
        artifact_kind, owner, name = match.groups()
        path_kind = (artifact_kind or "").lower()
        artifact_type = {"datasets": "dataset", "spaces": "space"}.get(
            path_kind, "model"
        )
        owner = owner.rstrip(".,;:!?)]}")
        name = re.sub(r"\.git$", "", name.rstrip(".,;:!?)]}"), flags=re.IGNORECASE)
        if not owner or not name or name in {".", ".."}:
            continue
        url = f"https://huggingface.co/{path_kind + '/' if path_kind else ''}{owner}/{name}"
        found.setdefault(
            url,
            HuggingFaceLink(
                url=url,
                type=artifact_type,
                id=f"{owner}/{name}",
            ),
        )
    return list(found.values())


def extract_latex_equations(text: str, *, limit: int = 25) -> list[str]:
    """Collect bounded math expressions to ground structured equation explanations."""
    equations: list[str] = []
    for pattern in _EQUATION_PATTERNS:
        for match in pattern.finditer(text):
            equation = match.group(match.lastindex or 1)
            if pattern is _EQUATION_PATTERNS[2]:
                equation = match.group(2)
            equation = re.sub(r"\s+", " ", equation).strip()
            if equation and equation not in equations:
                equations.append(equation[:1500])
                if len(equations) >= limit:
                    return equations
    return equations


_EVIDENCE = re.compile(r"\b(results?|experiments?|evaluat\w*|benchmarks?|tables?|outperform\w*|baseline|accuracy|F1|BLEU|WER)\b", re.I)


_TRAINING = re.compile(
    r"\b(training|hardware|GPUs?|TPUs?|parameters?|hyperparameters?|optimizer|dropout|"
    r"learning rate|batch size|warmup|datasets?|corpus|corpora)\b", re.I
)
_COMPARISON = re.compile(r"\b(baselines?|compared|comparison|outperform\w*|previous best|table\s+\d+)\b", re.I)


def evidence_windows(source, pattern, count, before, after):
    spans = []
    for match in pattern.finditer(source):
        if not spans or match.start() >= spans[-1][1]:
            spans.append((max(0, match.start() - before), min(len(source), match.end() + after)))
    if len(spans) > count:
        spans = [spans[i * (len(spans) - 1) // (count - 1)] for i in range(count)]
    return "\n".join(source[start:end] for start, end in spans)


_DEVICE = re.compile(
    r"\b(?:we\s+(?:trained|train)(?:\s+(?:our|the)\s+models?)?|(?:our|the)\s+models?\s+(?:was|were)\s+trained)"
    r"\s+(?:on|using|with)\s+(?P<value>\d+\s+(?:NVIDIA\s+|AMD\s+)?[A-Za-z0-9-]+\s+(?:GPUs?|TPUs?))\b", re.I
)
_PARAMETERS = re.compile(
    r"\b(?:our|the)\s+(?:base\s+|large\s+)?model\s+(?:has|contains|uses)\s+"
    r"(?P<value>[\d,.]+\s*(?:[MBK]|million|billion)?\s+(?:trainable\s+)?parameters)\b", re.I
)


def unique_quote(pattern, evidence):
    values = {match["value"] for match in pattern.finditer(evidence)}
    return values.pop() if len(values) == 1 else None


def table_baselines(benchmark, evidence):
    """Read explicit baseline columns only when the row also identifies the paper's score."""
    header = []
    for line in evidence.splitlines():
        if "|" not in line:
            header = []
            continue
        cells = [part.strip().strip("*").strip() for part in line.strip().strip("|").split("|")]
        labels = [cell.casefold() for cell in cells]
        if "baseline" in labels or "baseline score" in labels:
            header = labels
            continue
        if len(header) != len(cells) or not {benchmark.dataset.casefold(), benchmark.metric.casefold()} <= set(labels):
            continue
        own = [cell for key, cell in zip(header, cells) if key in {"ours", "our model", "score"}]
        if own != [benchmark.score]:
            continue
        for key, value in zip(header, cells):
            if key in {"baseline", "baseline score"} and re.fullmatch(r"[+-]?\d+(?:\.\d+)?%?", value):
                yield value


def explicit_baseline(benchmark, evidence):
    # Only recover a labeled score on the same line as this dataset, metric and result.
    label = re.compile(r"\b(?:baseline|previous best)\s*(?:score(?:\s+of)?|was|of|[:=])?\s+"
                       r"(?P<value>[+-]?\d+(?:\.\d+)?%?)(?=\s|[,;.)]|$)", re.I)
    result = re.compile(r"(?<![\d.])" + re.escape(benchmark.score) + r"(?!\d|\.\d)", re.I)
    scores = set(table_baselines(benchmark, evidence))
    for line in evidence.splitlines():
        if len(line) > 600 or not result.search(line):
            continue
        if all(re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", line, re.I)
               for value in (benchmark.dataset, benchmark.metric)):
            scores.update(match["value"] for match in label.finditer(line))
    return scores.pop() if len(scores) == 1 else None


def evidence_context(raw_text, sections):
    """Reserve space for evidence anywhere in long PDFs, including inline tables."""
    samples = []
    for section in sections:
        get = section.get if isinstance(section, dict) else lambda k, default: getattr(section, k, default)
        title, content = get("title", ""), get("content", "") or ""
        if not content:
            continue
        priority = 0 if _EVIDENCE.search(title) else 1 if re.search("method|conclusion", title, re.I) else 2
        samples.append((priority, f"{title}\n{content[:1600] if len(content) > 2400 else content}\n{content[-800:] if len(content) > 2400 else ''}"))
    source = raw_text or "\n".join(piece for _, piece in samples)
    # Reserve independent budgets so long introductions or dense results cannot crowd out training details.
    training = evidence_windows(source, _TRAINING, 5, 220, 950)
    comparisons = evidence_windows(source, _COMPARISON, 4, 480, 1150)
    results = evidence_windows(source, _EVIDENCE, 6, 200, 780)
    ordered = "\n".join(piece for _, piece in sorted(samples, key=lambda pair: pair[0]))
    return "\n\n".join((training[:6000], comparisons[:6600], results[:6000],
                        ordered[:6900], source[:2300], source[-2100:]))[:30000]


class PaperInsightsExtractor:
    """Generate validated triage, reproducibility, benchmarks, and equation insights."""

    def __init__(
        self,
        llm_client: Any,
        *,
        model: str | None = None,
        github_enrichment: bool = True,
        generation_timeout_seconds: float = 75,
    ):
        self.llm_client = llm_client
        self.model = model
        self.github_enrichment = github_enrichment
        self.generation_timeout_seconds = generation_timeout_seconds

    async def extract(
        self,
        *,
        title: str,
        abstract: str,
        raw_text: str = "",
        sections: list[Any] | None = None,
    ) -> PaperInsightsData:
        section_text = self._format_sections(sections or [])
        source_text = "\n\n".join(part for part in (abstract, raw_text, section_text) if part)
        repositories = extract_code_repositories(source_text)
        huggingface_links = extract_huggingface_links(source_text)
        if self.github_enrichment and repositories:
            repositories = await self._enrich_github_repositories(repositories)

        self.last_usage = {}
        bounded_text = evidence_context(raw_text or section_text, sections or [])
        equations = extract_latex_equations(bounded_text)[:5]
        prompt = (
            "Analyze this arXiv paper using only the supplied title, abstract, and extracted text. "
            "Return the requested JSON schema. Do not invent results, baselines, limitations, hardware, "
            "parameters, datasets, or symbol definitions; use empty lists or null when evidence is absent. "
            "Keep the triage concise enough for a 30-second research decision. Extract benchmarks only "
            "where supported by tables, captions, inline prose or evaluation sections. Include named benchmark/dataset, "
            "task, metric, exact score and units, plus an explicitly reported comparison baseline when present. "
            "Read the comparison rows AND column headings. Copy the baseline score for the same dataset, "
            "split and metric; use null if the pairing is ambiguous. Never derive a score from a delta. "
            "Fill reproducibility_specs independently: copy dataset names, compute_hardware including device count, "
            "model_parameters including base/large variants, and named hyperparameters with their stated values. "
            "Quote literal source phrases; separate disjoint hardware or parameter phrases with semicolons. "
            "Only include experimental settings used by the authors. Expand author macros to standard KaTeX "
            "in both latex and symbol fields. "
            "Keep distinct datasets and metrics separate. Theoretical work can have zero benchmarks. "
            "Return 3-6 canonical technical methods or architectures introduced or used by the paper. "
            "For each benchmark, provide numeric_value when its score is numeric and set higher_is_better "
            "to false for error, loss, latency, WER, or perplexity metrics; otherwise default it to true. "
            "Return the 3-5 most important equations when supported by the paper (at most five); otherwise "
            "return fewer. Explain equations and define symbols only when supported by the source.\n\n"
            f"TITLE:\n{title[:1000]}\n\nABSTRACT:\n{abstract[:6000]}\n\n"
            f"EXTRACTED LATEX EQUATIONS:\n{json.dumps(equations, ensure_ascii=False)}\n\n"
            f"EXTRACTED PAPER TEXT:\n{bounded_text}\n\n"
            "JSON schema:\n"
            + json.dumps(GeneratedPaperInsights.model_json_schema(), ensure_ascii=False)
        )
        try:
            response = await asyncio.wait_for(
                self.llm_client.generate(
                    model=self.model,
                    prompt=prompt,
                    stream=False,
                    format=GeneratedPaperInsights.model_json_schema(),
                    options={"temperature": 0},
                ),
                timeout=self.generation_timeout_seconds,
            )
            self.last_usage = (response.get("usage_metadata") or {}) if isinstance(response, dict) else {}
            raw_response = response.get("response") if isinstance(response, dict) else response
            payload = json.loads(raw_response) if isinstance(raw_response, str) else raw_response
            if not isinstance(payload, dict):
                raise ValueError("LLM returned no structured paper insight response")
            rows = payload.get("benchmarks")
            if rows is not None and not isinstance(rows, list):
                raise ValueError("Expected a list of benchmarks")
            generated = GeneratedPaperInsights.model_validate({**payload, "benchmarks": []})
        except asyncio.TimeoutError:
            raise
        except (ValidationError, ValueError):
            raise
        except Exception:
            logger.exception("Paper insight generation failed for title %r", title[:120])
            raise

        if not any((generated.triage.problem.strip(), generated.triage.core_delta.strip(), generated.triage.main_result.strip())):
            raise ValueError("Insight output has no substantive triage")
        source = abstract[:6000] + "\n" + bounded_text
        scores = ScoreEvidence(source)
        for index, raw in enumerate(rows or [], 1):
            try:
                benchmark = BenchmarkInsight.model_validate(raw)
                if not benchmark.baseline_score:
                    benchmark.baseline_score = explicit_baseline(benchmark, source)
                scores.validate(benchmark)
            except ValidationError as exc:
                reason = exc.errors(include_input=False)[0]
                logger.warning("Dropping benchmark %d for %r: %s at %s", index, title[:120],
                               reason["type"], reason["loc"])
                continue
            except ValueError as exc:
                logger.warning("Dropping benchmark %d for %r: %s", index, title[:120], exc)
                continue
            generated.benchmarks.append(benchmark)
        specs = generated.reproducibility_specs
        evidence = " ".join((abstract[:6000] + " " + bounded_text).casefold().split())

        def quoted(value):
            return bool(value.strip()) and " ".join(value.casefold().split()) in evidence

        specs.datasets = [dataset for dataset in specs.datasets if quoted(dataset)]
        for field in ("compute_hardware", "model_parameters"):
            value = getattr(specs, field)
            if value:
                phrases = [part.strip() for part in value.split(";") if quoted(part)]
                setattr(specs, field, "; ".join(phrases) or None)
        if not specs.compute_hardware:
            specs.compute_hardware = unique_quote(_DEVICE, bounded_text)
        if not specs.model_parameters:
            specs.model_parameters = unique_quote(_PARAMETERS, bounded_text)
        specs.hyperparameters = {key: value for key, value in specs.hyperparameters.items()
                                 if quoted(key.replace("_", " ")) and quoted(value)}
        return PaperInsightsData(
            **generated.model_dump(),
            code_repositories=[repository.model_dump() for repository in repositories],
            huggingface_links=[link.model_dump() for link in huggingface_links],
        )

    @staticmethod
    def _format_sections(sections: list[Any]) -> str:
        rendered = []
        for section in sections:
            if isinstance(section, dict):
                title = section.get("title", "")
                content = section.get("content", "")
            else:
                title = getattr(section, "title", "")
                content = getattr(section, "content", "")
            if content:
                rendered.append(f"## {title}\n{content}")
        return "\n\n".join(rendered)

    async def _enrich_github_repositories(
        self, repositories: list[CodeRepositoryInsight]
    ) -> list[CodeRepositoryInsight]:
        github_repositories = [repo for repo in repositories if "github.com/" in repo.url][:3]
        if not github_repositories:
            return repositories
        async with httpx.AsyncClient(timeout=httpx.Timeout(3.0)) as client:
            enriched = await asyncio.gather(
                *(self._fetch_github_metadata(client, repo) for repo in github_repositories)
            )
        updates = {repo.url: repo for repo in enriched}
        return [updates.get(repo.url, repo) for repo in repositories]

    @staticmethod
    async def _fetch_github_metadata(
        client: httpx.AsyncClient, repository: CodeRepositoryInsight
    ) -> CodeRepositoryInsight:
        try:
            response = await client.get(
                f"https://api.github.com/repos/{repository.owner}/{repository.repo}",
                headers={"Accept": "application/vnd.github+json"},
            )
            if response.status_code != 200:
                logger.debug(
                    "GitHub metadata unavailable for %s (HTTP %s)",
                    repository.url,
                    response.status_code,
                )
                return repository
            metadata = response.json()
            return repository.model_copy(
                update={
                    "stars": metadata.get("stargazers_count"),
                    "language": metadata.get("language"),
                    "description": metadata.get("description"),
                }
            )
        except (httpx.HTTPError, ValueError):
            logger.debug("GitHub metadata lookup failed for %s", repository.url, exc_info=True)
            return repository
