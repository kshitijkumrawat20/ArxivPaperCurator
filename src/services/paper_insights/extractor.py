"""Deterministic code-link discovery and structured paper insight generation."""

import asyncio
import json
import logging
import re
from typing import Any

import httpx
from pydantic import ValidationError

from src.schema.api.paper_insights import (
    CodeRepositoryInsight,
    GeneratedPaperInsights,
    HuggingFaceLink,
    PaperInsightsData,
)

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
    snippets, end = [], 0
    for match in _EVIDENCE.finditer(source):
        if match.start() >= end:
            end = match.end() + 850
            snippets.append(source[max(0, match.start()-200):end])
    # Spread the evidence budget across the paper (captions often occur late).
    selected = [snippets[i * (len(snippets)-1) // 9] for i in range(10)] if len(snippets) > 10 else snippets
    ordered = "\n".join(piece for _, piece in sorted(samples, key=lambda pair: pair[0]))
    return "\n\n".join([ordered[:12500], "\n".join(selected)[:11500], source[:3000], source[-2500:]])[:30000]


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
            if isinstance(raw_response, dict):
                generated = GeneratedPaperInsights.model_validate(raw_response)
            elif isinstance(raw_response, str):
                generated = GeneratedPaperInsights.model_validate_json(raw_response)
            else:
                raise ValueError("LLM returned no structured paper insight response")
        except asyncio.TimeoutError:
            raise
        except (ValidationError, ValueError):
            raise
        except Exception:
            logger.exception("Paper insight generation failed for title %r", title[:120])
            raise

        if not any((generated.triage.problem.strip(), generated.triage.core_delta.strip(), generated.triage.main_result.strip())):
            raise ValueError("Insight output has no substantive triage")
        numbers = re.compile(r"(?<!\d)[+-]?\d+(?:\.\d+)?")
        supported = set(numbers.findall((abstract[:6000] + bounded_text).replace(",", "")))
        for benchmark in generated.benchmarks:
            for value in (benchmark.score, benchmark.baseline_score or ""):
                if not set(numbers.findall(value.replace(",", ""))) <= supported:
                    raise ValueError("Benchmark value missing from supplied evidence")
            if benchmark.numeric_value is not None and benchmark.numeric_value not in {
                float(value) for value in numbers.findall(benchmark.score.replace(",", ""))
            }:
                raise ValueError("Benchmark numeric_value does not match the reported score")
            if not all(field.strip() for field in (benchmark.task, benchmark.dataset, benchmark.metric, benchmark.score)):
                raise ValueError("Incomplete benchmark")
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
