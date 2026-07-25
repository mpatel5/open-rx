"""Duplicate therapy finding family — sole producer for class/ingredient overlap."""

from __future__ import annotations

from typing import Any

from backend.models.finding_explanation import FindingExplanation
from backend.services.clinical.duplicate_therapy_detection import detect_duplicate_therapy

EMPTY_DUPLICATE_THERAPY_REPORT: dict[str, Any] = {
    "duplicate_therapy_count": 0,
    "duplicates": [],
}


def evaluate_duplicate_therapy_report(
    *,
    medications: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Produce duplicate therapy findings through Clinical Intelligence.

    This is the only authorized runtime producer for duplicate therapy reports.
    """
    report = detect_duplicate_therapy(medications)
    explanation = FindingExplanation(
        why="Regimen medications share an active ingredient or therapeutic drug class.",
        reasoning_steps=(
            "Normalize medications",
            "Resolve RxNorm ingredients and therapeutic classes",
            "Match overlapping ingredient or class pairs",
            "Compare duplicate therapy policy",
        ),
    )
    explanation_extra = explanation.to_extra()
    enriched: list[dict[str, Any]] = []
    for entry in report.get("duplicates") or []:
        row = dict(entry)
        row.update(explanation_extra)
        row["finding_family"] = "duplicate_therapy"
        row["producer"] = "clinical_intelligence"
        enriched.append(row)
    return {
        "duplicate_therapy_count": len(enriched),
        "duplicates": enriched,
        "coverage_note": (
            "Duplicate therapy evaluated via Clinical Intelligence "
            "(RxNorm ingredient identity and therapeutic class overlap)."
        ),
    }
