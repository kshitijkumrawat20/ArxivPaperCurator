"""Verify generated score measurements against the text supplied to the model."""

import math
import re
from decimal import Decimal

from src.schema.api.paper_insights import BenchmarkInsight


_NUMBER = r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d{1,3})?"
_MEASUREMENT = re.compile(
    rf"(?<![\w.])(?P<mean>{_NUMBER})(?P<pct>\s*%)?"
    rf"(?:\s*±\s*(?P<error>{_NUMBER})(?P<error_pct>\s*%)?)?(?!\d|\.\d)"
)


def _normalize(text):
    return text.replace("−", "-").replace("+/-", "±").replace(r"\pm", "±").replace(r"\%", "%")


def _quantity(number, percent):
    value = Decimal(number.replace(",", ""))
    # Keep the printed scale along with its unit. A bare fractional score may also
    # be written as a percentage, but two different bare values are never equivalent.
    return (value, bool(percent))


def _matches(mean, error, observed, uncertainty):
    if error is not None and uncertainty is None:
        return False
    factors = (1,)
    if mean[1] != observed[1]:
        factors = (1, Decimal("0.01") if mean[1] else 100)
    # The center and its uncertainty must come from one measurement on one scale.
    return any(mean[0] * factor == observed[0] and
               (error is None or error[0] * factor == uncertainty[0]) for factor in factors)


def _measurement(match):
    percent = match["pct"] or match["error_pct"]
    mean = _quantity(match["mean"], percent)
    error = _quantity(match["error"], percent) if match["error"] else None
    return mean, error


class ScoreEvidence:
    def __init__(self, text):
        self.text = " ".join(_normalize(text).casefold().split())
        self.measurements = {_measurement(m) for m in _MEASUREMENT.finditer(self.text)}

    def verify(self, score):
        normalized = " ".join(_normalize(score).casefold().split())
        if normalized in {"", "n/a", "none", "unknown", "not reported", "unavailable", "-", "—"}:
            raise ValueError("missing score")
        matches = list(_MEASUREMENT.finditer(normalized))
        if len(matches) != 1:
            # Qualitative values and compound scores require literal support.
            if not normalized or not re.search(r"(?<!\w)" + re.escape(normalized) + r"(?!\w)", self.text):
                raise ValueError("compound or textual score missing from evidence")
            return None, set()
        mean, error = _measurement(matches[0])
        acceptable = set()
        for observed, uncertainty in self.measurements:
            if _matches(mean, error, observed, uncertainty):
                acceptable.add(mean[0])
                if mean[1]:
                    acceptable.add(mean[0] / 100)
                if observed[1]:
                    acceptable.add(observed[0])
        if acceptable:
            return mean[0], acceptable
        raise ValueError("score or uncertainty missing from evidence")

    def validate(self, row: BenchmarkInsight):
        if not all(field.strip() for field in (row.task, row.dataset, row.metric, row.score)):
            raise ValueError("incomplete benchmark")
        mean, acceptable = self.verify(row.score)
        if row.baseline_score:
            self.verify(row.baseline_score)
        if mean is None:
            if row.numeric_value is not None:
                raise ValueError("ambiguous numeric value")
            return
        if row.numeric_value is not None and Decimal(str(row.numeric_value)) not in acceptable:
            raise ValueError("numeric value disagrees with reported score")
        numeric = float(mean)
        if not math.isfinite(numeric):
            raise ValueError("non-finite benchmark")
        row.numeric_value = numeric
