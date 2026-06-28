"""
OpenRx Module: Clinical Text

HARDCODED
----------
• Excerpt and recommendation display length limits
• FDA section header stripping patterns
"""

from __future__ import annotations

import re

# Display-only limit for terminal/console summaries. Engine JSON keeps full text.
MAX_RECOMMENDATION_CHARS = 220
EXCERPT_DISPLAY_MAX = 250

_SECTION_HEADER_RE = re.compile(
    r"^(CONTRAINDICATIONS|WARNINGS|BOXED WARNING|PRECAUTIONS|DRUG INTERACTIONS|"
    r"OVERDOSAGE|DOSAGE AND ADMINISTRATION)[:\s-]*",
    re.IGNORECASE,
)


def truncate_excerpt(text: str | None, max_length: int = EXCERPT_DISPLAY_MAX) -> str:
    """Truncate FDA label excerpts for clinician-facing JSON; full text stays in module reports."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    cleaned = _SECTION_HEADER_RE.sub("", cleaned).strip()
    if not cleaned:
        return ""
    if len(cleaned) <= max_length:
        return cleaned
    cutoff = cleaned.rfind(" ", 0, max_length)
    if cutoff < max_length // 2:
        cutoff = max_length
    return cleaned[:cutoff].rstrip() + "..."


def format_recommendation(text: str | None) -> str:
    """Clip long recommendations at a word boundary for clinician display."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if len(cleaned) <= MAX_RECOMMENDATION_CHARS:
        return cleaned
    cutoff = cleaned.rfind(" ", 0, MAX_RECOMMENDATION_CHARS)
    if cutoff < MAX_RECOMMENDATION_CHARS // 2:
        cutoff = MAX_RECOMMENDATION_CHARS
    return cleaned[:cutoff].rstrip() + "..."
