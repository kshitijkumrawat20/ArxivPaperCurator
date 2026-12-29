"""Remove layout debris in extracted prose, preserving delimited equations and code."""
import re

ARTIFACT = re.compile(
    r"(?P<keep>\$\$[\s\S]*?\$\$|\$[^$\n]+\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|"
    r"\\begin\{(?P<env>equation\*?|align\*?|gather\*?|math|displaymath)\}[\s\S]*?\\end\{(?P=env)\}|"
    r"(?P<ticks>\x60+)[\s\S]*?(?P=ticks))"
    r"|\\color(?:\{[^{}\n]*\}|red\b|blue\b)|\\scalebox(?:\{[\d.]+\}|[\d.]+)"
    r"|\\tikzset\b(?:\{(?:[^{}]|\{[^{}]*\})*\})?|\\includegraphics(?:\[[^\]\n]*\])?\{[^{}\n]*\}"
    r"|\[scale\s*=[^\]\n]+\](?:Figures|figures)/[\w./-]+|\\author(?=[A-Z{])"
)


def sanitize_reader_text(text: str) -> str:
    return ARTIFACT.sub(lambda match: match["keep"] or "", text)
