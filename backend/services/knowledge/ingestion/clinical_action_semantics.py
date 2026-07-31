"""Clinical action semantics for source-derived guideline language."""

from __future__ import annotations

import re
from typing import Any

CLINICAL_ACTION_SEMANTICS_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bis contraindicated\b", re.IGNORECASE), "contraindicated"),
    (re.compile(r"\bshould be avoided\b", re.IGNORECASE), "avoid"),
    (re.compile(r"\bshould not be\b", re.IGNORECASE), "not_recommended"),
    (re.compile(r"\bavoid\b", re.IGNORECASE), "avoid"),
    (re.compile(r"\bdiscontinuing\b", re.IGNORECASE), "minimize"),
    (re.compile(r"\breduce\b.*\bbleeding risk\b", re.IGNORECASE), "minimize"),
    (re.compile(r"\buse (?:with )?caut(?:ion|iously)\b", re.IGNORECASE), "use_cautiously"),
    (re.compile(r"\bmonitor\b", re.IGNORECASE), "monitor"),
    (re.compile(r"\bconsider (?:an )?alternative\b", re.IGNORECASE), "consider_alternative"),
    (re.compile(r"\bshould be evaluated\b", re.IGNORECASE), "requires_evaluation"),
    (re.compile(r"\bis recommended\b", re.IGNORECASE), "recommended"),
    (re.compile(r"\bincreases? the risk of bleeding\b", re.IGNORECASE), "increased_bleeding_risk"),
)


def classify_clinical_action_semantics(source_text: str) -> dict[str, Any]:
    """Classify distinct clinical action semantics without collapsing them."""
    matched = [
        label for pattern, label in CLINICAL_ACTION_SEMANTICS_PATTERNS if pattern.search(source_text)
    ]
    unique = list(dict.fromkeys(matched))
    primary = unique[0] if unique else "unclassified"
    return {
        "primaryClinicalActionSemantics": primary,
        "clinicalActionSemantics": unique,
    }


def severity_cap_for_semantics(semantics: list[str]) -> str:
    """Prevent automatic severity upgrades beyond what source language supports."""
    if "contraindicated" in semantics:
        return "high"
    if any(item in semantics for item in ("avoid", "not_recommended")):
        return "moderate"
    if any(item in semantics for item in ("minimize", "use_cautiously", "monitor", "consider_alternative")):
        return "moderate"
    if "requires_evaluation" in semantics or "increased_bleeding_risk" in semantics:
        return "low"
    return "low"
