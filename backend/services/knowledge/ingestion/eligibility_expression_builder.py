"""Generic expression-tree builders for source-derived patient eligibility."""

from __future__ import annotations

import re
from typing import Any

_SEX_SPECIFIC_CALCULATOR_RE = re.compile(
    r"(?P<calculator>[A-Za-z0-9\u2080-\u209F\u00b2\u00b3\-]+?)"
    r"\s+score of (?P<male_threshold>\d+) or greater in men, or "
    r"(?P<female_threshold>\d+) or greater in women",
    re.IGNORECASE,
)


def normalize_calculator_code(source_name: str) -> str:
    """Normalize a source calculator label to a governed calculator code."""
    folded = (
        str(source_name or "")
        .lower()
        .replace("\u2082", "2")
        .replace("\u00b2", "2")
        .replace("\u2083", "3")
        .replace("\u00b3", "3")
        .replace("-", "")
        .replace(" ", "")
    )
    if "cha2ds2vasc" in folded:
        return "cha2ds2_vasc"
    if "hasbled" in folded:
        return "has_bled"
    return re.sub(r"[^a-z0-9]+", "_", str(source_name or "").strip().lower()).strip("_")


def build_sex_specific_calculator_threshold_expression(
    *,
    calculator_code: str,
    male_threshold: int,
    female_threshold: int,
) -> dict[str, Any]:
    """Build (male AND score >= male_threshold) OR (female AND score >= female_threshold)."""
    return {
        "kind": "any",
        "expressions": [
            {
                "kind": "all",
                "expressions": [
                    {
                        "kind": "comparison",
                        "factType": "demographic",
                        "code": "sex",
                        "operator": "==",
                        "value": "male",
                    },
                    {
                        "kind": "comparison",
                        "factType": "calculator",
                        "code": calculator_code,
                        "operator": ">=",
                        "value": male_threshold,
                    },
                ],
            },
            {
                "kind": "all",
                "expressions": [
                    {
                        "kind": "comparison",
                        "factType": "demographic",
                        "code": "sex",
                        "operator": "==",
                        "value": "female",
                    },
                    {
                        "kind": "comparison",
                        "factType": "calculator",
                        "code": calculator_code,
                        "operator": ">=",
                        "value": female_threshold,
                    },
                ],
            },
        ],
    }


_PATIENTS_WITH_CONDITION_RE = re.compile(
    r"\b(?:for\s+)?patients with\s+(?P<condition>[^,;.]+)",
    re.IGNORECASE,
)
_IN_PATIENTS_WITH_CONDITION_RE = re.compile(
    r"\bin patients with\s+(?P<condition>[^,;.]+)",
    re.IGNORECASE,
)


def build_condition_presence_expression(condition_phrase: str) -> dict[str, Any]:
    normalized = re.sub(r"\s+", " ", condition_phrase or "").strip().lower()
    return {
        "kind": "comparison",
        "factType": "diagnosis",
        "code": normalized,
        "operator": "contains",
        "value": normalized,
    }


def extract_condition_presence_expression(source_text: str) -> dict[str, Any] | None:
    """Extract a simple diagnosis-presence expression from source language."""
    for pattern in (_PATIENTS_WITH_CONDITION_RE, _IN_PATIENTS_WITH_CONDITION_RE):
        match = pattern.search(source_text)
        if match:
            return build_condition_presence_expression(match.group("condition"))
    return None


def extract_sex_specific_calculator_expression(source_text: str) -> dict[str, Any] | None:
    """Extract a sex-specific calculator threshold expression from source language."""
    match = _SEX_SPECIFIC_CALCULATOR_RE.search(source_text)
    if not match:
        return None
    return build_sex_specific_calculator_threshold_expression(
        calculator_code=normalize_calculator_code(match.group("calculator")),
        male_threshold=int(match.group("male_threshold")),
        female_threshold=int(match.group("female_threshold")),
    )
