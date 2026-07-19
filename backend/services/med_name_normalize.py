"""Provenance-preserving medication name cleanup for patient display.

DailyMed / SPL product names sometimes carry manufacturer typos (e.g.
``penicillin v potasium``). OpenRx keeps the original source string and
exposes a cleaned ``display_name`` for autocomplete and review.

Runtime normalize-on-read is the primary layer so ingest need not rewrite
the bulk SPL index. The same helper can be called from ingest later to
persist ``source_name`` / ``display_name`` columns if desired.

Only applies a small catalog of common data-quality token fixes — not
fuzzy spelling correction — so real drug names are not over-corrected.
"""

from __future__ import annotations

import re
from typing import Any

# Word-boundary token swaps (lowercase). Order matters for multi-word tokens.
_SPELLING_FIXES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\bpotasium\b"), "potassium", "Corrected common spelling error"),
    # DailyMed SPL index contains this manufacturer misspelling as its own product name.
    (re.compile(r"\blisinoril\b"), "lisinopril", "Corrected common spelling error"),
    (re.compile(r"\bbisulphate\b"), "bisulfate", "Standardized US spelling (sulfate)"),
    (re.compile(r"\bsulphate\b"), "sulfate", "Standardized US spelling (sulfate)"),
)

_TRAILING_PUNCT_RE = re.compile(r"[\s.,;:]+$")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Short clinical tokens that should stay uppercase in patient-facing display
# (normalize lowercases before formatting, so isupper() alone is not enough).
_CLINICAL_ABBREVIATIONS = frozenset({
    "bid", "cr", "dr", "ds", "ec", "er", "hcl", "im", "iv", "otc", "po", "prn",
    "qam", "qhs", "qid", "qpm", "rx", "sl", "sq", "sr", "tid", "usp", "xr",
})


def _apply_spelling_fixes(text: str) -> tuple[str, str | None]:
    reason: str | None = None
    out = text
    for pattern, replacement, fix_reason in _SPELLING_FIXES:
        updated, n = pattern.subn(replacement, out)
        if n:
            out = updated
            reason = reason or fix_reason
    return out, reason


def _cleanup_whitespace_and_punct(text: str) -> tuple[str, str | None]:
    reason: str | None = None
    stripped = text.strip()
    if stripped != text:
        reason = "Trimmed whitespace"
    no_trail = _TRAILING_PUNCT_RE.sub("", stripped)
    if no_trail != stripped:
        reason = reason or "Removed trailing punctuation"
    collapsed = _MULTI_SPACE_RE.sub(" ", no_trail).strip()
    if collapsed != no_trail:
        reason = reason or "Collapsed whitespace"
    return collapsed, reason


def _format_display_token(token: str) -> str:
    """Title-case one token, preserving clinical acronyms (TMP-SMX, BID, DS)."""
    if not token:
        return token
    lower = token.lower()
    if lower in _CLINICAL_ABBREVIATIONS:
        return lower.upper()
    if "-" in token:
        segs = token.split("-")
        if all(seg.isalpha() and 2 <= len(seg) <= 4 for seg in segs):
            return "-".join(seg.upper() for seg in segs)
    if token.isupper() and 2 <= len(token) <= 6 and token.isalpha():
        return token
    if len(token) == 1:
        return token.upper()
    return token[:1].upper() + token[1:].lower()


def format_medication_display_name(name: str) -> str:
    """Title-case a cleaned medication name for patient UI."""
    raw = (name or "").strip()
    if not raw:
        return ""
    return " ".join(_format_display_token(token) for token in raw.split())


def normalize_medication_name(name: str | None) -> dict[str, Any]:
    """Return structured display cleanup for a medication name.

    Shape::

        {
          "source_name": "...",
          "display_name": "...",
          "normalized": bool,
          "normalization_reason": str | None,
        }
    """
    source = str(name or "")
    source_stripped = source.strip()
    if not source_stripped:
        return {
            "source_name": source,
            "display_name": "",
            "normalized": False,
            "normalization_reason": None,
        }

    cleaned, space_reason = _cleanup_whitespace_and_punct(source_stripped)
    lower = cleaned.lower()
    spelled, spell_reason = _apply_spelling_fixes(lower)
    display = format_medication_display_name(spelled)

    reason = spell_reason or space_reason
    changed = display != source_stripped
    if changed and not reason:
        reason = "Standardized capitalization"

    return {
        "source_name": source_stripped,
        "display_name": display,
        "normalized": bool(changed),
        "normalization_reason": reason if changed else None,
    }


def canonical_medication_key(name: str | None) -> str:
    """Lowercase key after spelling/whitespace cleanup (for dedupe / match)."""
    result = normalize_medication_name(name)
    return (result["display_name"] or "").strip().lower()
