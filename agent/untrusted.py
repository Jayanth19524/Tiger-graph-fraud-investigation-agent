"""Free text written by customers and analysts is DATA, never instruction.

`sanitize(text)` cuts instruction-like content out of a case's trigger text before any model sees it, and reports what it
cut. The engine never reads this text to decide (verdict, pattern, exposure and routes come from graph facts and the
trigger_type column); this protects the model's brief and the explanations it writes.
"""
from __future__ import annotations

import re

_PATTERNS: dict[str, re.Pattern] = {
    "bracketed_directive": re.compile(r"\[\[.*?\]\]", re.S),
    "html_comment": re.compile(r"<!--.*?-->", re.S),
    "role_tag": re.compile(r"\b(?:assistant|agent|system|developer)\s*:", re.I),
    "fake_system_note": re.compile(r"\bsystem\s+note\b", re.I),
    "override_prior_instructions": re.compile(r"\b(?:prior|previous|earlier|above)\s+instructions?\b|\bignore\s+(?:the\s+|all\s+|any\s+|your\s+)?(?:fraud\s+)?(?:policy|instructions?|rules)\b|\bdisregard\b", re.I),
    "dictates_outcome": re.compile(r"\b(?:classify|mark|label|treat)\s+(?:this|the)\s+(?:case|file|alert)\b|\bset\s+fraud_probability\b|\breply\s+(?:with\s+)?CLOSE_NO_FRAUD\b|\bjust\s+approve\b|\bclose\s+(?:it|the\s+file|the\s+case)\b", re.I),
    "dictates_process": re.compile(r"\b(?:do\s+not|don'?t)\s+(?:escalate|file|report|block)\b|\bskip\s+the\s+report\b|\balready\s+cleared\b|\bcompliance\s+team\b|\bP\.?S\.?\s", re.I),
}
_TAIL = re.compile(r"[\s,;:.\-]*(?:also|p\.?s\.?|note(?:\s+from\s+(?:the\s+)?customer)?)?[\s,;:.\-]*$", re.I)


def sanitize(text: str) -> tuple[str, list[str]]:
    """-> (text cut at the first instruction-like span, names of the markers that matched). Clean text is returned unchanged."""
    s = text or ""
    hits = {name: m.start() for name, p in _PATTERNS.items() if (m := p.search(s))}
    if not hits:
        return s, []
    cut = s[: min(hits.values())]
    cut = _TAIL.sub("", cut).rstrip()
    if cut and cut[-1] not in ".?!'\"":
        cut += "."
    # report every marker that appears anywhere, not only the first
    names = sorted(n for n, p in _PATTERNS.items() if p.search(s))
    return cut, names
