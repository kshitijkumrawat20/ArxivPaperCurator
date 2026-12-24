"""Normalize extracted math identifiers for the paper reader."""
import re
from pathlib import Path

# Alphabetic control words from the frontend's KaTeX 0.19.1 function, macro and symbol registries.
_KATEX_COMMANDS = frozenset(Path(__file__).with_name("katex_commands.txt").read_text().split())
_DIMENSIONS = {"dmodel": r"d_{\text{model}}", "dk": "d_{k}", "dv": "d_{v}", "dff": "d_{ff}"}
_COMMAND = re.compile(r"\\([A-Za-z]+)")


def normalize_equation(text: str) -> str:
    def replace(match):
        name = match[1]
        if name in _DIMENSIONS:
            return _DIMENSIONS[name]
        if name in _KATEX_COMMANDS:
            return match[0]
        # Preserve an unresolved identifier as a label, without guessing its definition.
        return r"\mathrm{" + name + "}"
    return _COMMAND.sub(replace, text)
