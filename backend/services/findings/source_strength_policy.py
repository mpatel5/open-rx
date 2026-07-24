"""Source-backed severity mapping — generic phrase policy, no drug-specific knowledge."""

from __future__ import annotations

import re
from typing import Literal

from backend.models.clinical_contract import ClinicalSeverity, SEVERITY_POLICY_VERSION

ClinicalSeverityLiteral = Literal["high", "medium", "low"]

# Ordered patterns: first match wins. Patterns are source-language phrases only.
_STRENGTH_PATTERNS: list[tuple[re.Pattern[str], ClinicalSeverityLiteral]] = [
    (re.compile(r"\bcontraindicated\b", re.I), "high"),
    (re.compile(r"\bboxed\s+warning\b", re.I), "high"),
    (re.compile(r"\bavoid\s+concomitant\b", re.I), "high"),
    (re.compile(r"\bdo\s+not\s+use\b", re.I), "high"),
    (re.compile(r"\bnot\s+recommended\b", re.I), "medium"),
    (re.compile(r"\buse\s+with\s+caution\b", re.I), "medium"),
    (re.compile(r"\bmonitor\s+closely\b", re.I), "low"),
    (re.compile(r"\bmonitor\b", re.I), "low"),
]

_LEGACY_SEVERITY_MAP: dict[str, ClinicalSeverityLiteral] = {
    "critical": "high",
    "major": "high",
    "high": "high",
    "moderate": "medium",
    "medium": "medium",
    "needs_review": "medium",
    "low": "low",
    "none": "low",
}


def map_source_strength_to_severity(
    source_strength: str | None,
    *,
    fallback_severity: str | None = None,
    source_language: str | None = None,
) -> ClinicalSeverity:
    """
    Map a criterion's sourceStrength or source prose to high/medium/low.

  Policy: severity derives from documented source language, not per-drug rules.
    """
    for text in (source_strength, source_language):
        if not text:
            continue
        for pattern, severity in _STRENGTH_PATTERNS:
            if pattern.search(text):
                return severity

    if fallback_severity:
        mapped = _LEGACY_SEVERITY_MAP.get(str(fallback_severity).lower())
        if mapped:
            return mapped

    return "medium"


def severity_policy_version() -> str:
    return SEVERITY_POLICY_VERSION
