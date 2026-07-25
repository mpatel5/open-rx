"""Generic classification of guideline source-action language."""

from __future__ import annotations

import re
from typing import Any

PERMISSIVE_SOURCE_ACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bmay be used\b", re.IGNORECASE), "may_be_used"),
    (re.compile(r"\bis reasonable\b", re.IGNORECASE), "is_reasonable"),
    (re.compile(r"\bcan be considered\b", re.IGNORECASE), "can_be_considered"),
)

MANDATORY_SOURCE_ACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bis recommended\b", re.IGNORECASE), "is_recommended"),
    (re.compile(r"\bshould be performed\b", re.IGNORECASE), "should_be_performed"),
    (re.compile(r"\bshould be evaluated\b", re.IGNORECASE), "should_be_evaluated"),
)

SourceActionClassification = str


def classify_source_action(source_text: str) -> dict[str, Any]:
    """
    Classify whether source language expresses a mandatory requirement or optional strategy.

  Returns classification metadata only — no disease-specific branching.
    """
    permissive = [
        label for pattern, label in PERMISSIVE_SOURCE_ACTION_PATTERNS if pattern.search(source_text)
    ]
    mandatory = [
        label for pattern, label in MANDATORY_SOURCE_ACTION_PATTERNS if pattern.search(source_text)
    ]

    if mandatory and not permissive:
        if "should_be_evaluated" in mandatory:
            classification = "mandatory_evaluation_requirement"
        else:
            classification = "mandatory_treatment_requirement"
    elif permissive and not mandatory:
        classification = "optional_or_reasonable_strategy"
    elif mandatory and permissive:
        classification = "requires_review"
    else:
        classification = "unclassified"

    gap_eligible = classification == "mandatory_treatment_requirement"
    pair_evaluable = classification in {
        "mandatory_evaluation_requirement",
        "mandatory_treatment_requirement",
    }
    return {
        "sourceActionClassification": classification,
        "permissiveLanguage": permissive,
        "mandatoryLanguage": mandatory,
        "automaticGapEvaluationEligible": gap_eligible,
        "automaticPairEvaluationEligible": pair_evaluable,
    }
