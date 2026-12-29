"""Match citations in completed answers to retrieved arXiv sources."""
import re

ARXIV_ID = re.compile(r"(?<![\w.])(\d{4}\.\d{4,5}|[a-z][a-z.-]+/\d{7})(v\d+)?(?!\w)", re.I)
REFUSAL = re.compile(
    r"^(?:insufficient evidence\b|(?:sorry[,.: ]*|unfortunately[,.: ]*)?(?:i (?:can(?:not|'t)|could(?: not|n't)|am unable to) "
    r"(?:find|locate|answer|verify|identify|provide)|"
    r"i (?:do not|don't) have (?:enough|access|evidence|excerpts)|(?:the |these )?(?:retrieved |provided )?"
    r"(?:paper excerpts|excerpts|papers|sources|evidence|context) (?:do not|does not|don't|are insufficient)))", re.I
)


def cited_sources(answer: str, candidates: list[str | dict]) -> list[str]:
    if REFUSAL.match(answer.strip()):
        return []
    cited = {(m[1].lower(), m[2]) for m in ARXIV_ID.finditer(answer)}
    result = []
    for candidate in candidates:
        source = candidate.get("url") if isinstance(candidate, dict) else candidate
        if not isinstance(source, str) or source in result:
            continue
        match = ARXIV_ID.search(source)
        if match and any(base == match[1].lower() and (not version or not match[2] or version == match[2])
                         for base, version in cited):
            result.append(source)
    return result
