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

_BRACKET_SECTION_RE = re.compile(r"\[[^\]]+\]\s*")


def _coerce_clinical_text(text: str | None) -> str:
    """Normalize excerpt-like values to a single string before display cleanup.

    Allergy emit paths sometimes leave ``evidence`` as a list of evidence dicts;
    callers historically fell back to that field as an excerpt. Coerce safely so
    report serialization never crashes on non-string fragments.
    """
    if text is None:
        return ""
    if isinstance(text, str):
        return text
    if isinstance(text, dict):
        for key in ("evidence_excerpt", "citation", "excerpt", "text"):
            value = text.get(key)
            if isinstance(value, str) and value.strip():
                return value
        return ""
    if isinstance(text, (list, tuple)):
        parts = [_coerce_clinical_text(item) for item in text]
        return " ".join(part for part in parts if part)
    return str(text)


def clean_clinical_text(text: str | None) -> str:
    """Strip FDA section headers and bracket tags for clinician-facing recommendations."""
    cleaned = re.sub(r"\s+", " ", _coerce_clinical_text(text).strip())
    cleaned = _BRACKET_SECTION_RE.sub("", cleaned)
    cleaned = _SECTION_HEADER_RE.sub("", cleaned).strip()
    return cleaned


def is_usable_renal_dose_guidance(text: str | None) -> bool:
    """Return False for label fragments that should not be shown as renal dose guidance."""
    cleaned = clean_clinical_text(text)
    if len(cleaned) < 15:
        return False
    lower = cleaned.lower()
    if "overdosage" in lower:
        return False
    if lower.startswith("renal function is normal"):
        return False
    if "cannot be monitored" in lower:
        return False
    if lower.startswith(("known hypersensitivity", "contraindicated")):
        return False
    if lower in {
        "monitor renal function during therapy",
        "monitor renal function during therapy.",
    }:
        return False
    action_markers = (
        "reduce",
        "avoid",
        "contraindicated",
        "discontinue",
        "hold",
        "interval",
        " dose",
        " mg",
        "adjust",
        "review renal",
        "documented",
        "below 30",
        "crcl",
        "egfr",
        "extend",
        "max ",
    )
    if not any(marker in lower for marker in action_markers):
        return False
    return True


def summarize_supporting_excerpt(text: str | None, *, max_length: int = EXCERPT_DISPLAY_MAX) -> str:
    """Turn raw SPL fragments into a short clinician-facing supporting evidence line."""
    cleaned = clean_clinical_text(text)
    if not cleaned:
        return ""

    cleaned = re.sub(r"^\d+\.?\s*", "", cleaned)
    cleaned = re.sub(r"^table\s+\d+\s*:?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(
        r"^(dosage and administration|drug interactions|warnings and precautions|"
        r"contraindications|use in specific populations)\s*",
        "",
        cleaned,
        flags=re.I,
    ).strip()

    for separator in (". ", "; "):
        if separator in cleaned:
            first = cleaned.split(separator, 1)[0].strip().rstrip(".")
            if len(first) >= 24:
                cleaned = first + "."
                break

    cleaned = re.sub(r"\b(do not exceed doses greater than|do not exceed)\b", "Do not exceed", cleaned, flags=re.I)
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]

    return truncate_excerpt(cleaned, max_length=max_length)


def truncate_excerpt(text: str | None, max_length: int = EXCERPT_DISPLAY_MAX) -> str:
    """Truncate FDA label excerpts for clinician-facing JSON; full text stays in module reports."""
    cleaned = clean_clinical_text(text)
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
