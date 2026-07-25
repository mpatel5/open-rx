"""Clinical recommendations stage — Family #13."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.recommendation_contract import ClinicalRecommendation
from backend.services.intelligence.families.clinical_recommendations import evaluate_clinical_recommendations


def run_clinical_recommendations_stage(
    *,
    findings: list[Finding],
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    lactation_report: dict[str, Any] | None = None,
) -> tuple[list[ClinicalRecommendation], dict[str, Any]]:
    return evaluate_clinical_recommendations(
        findings=findings,
        patient=patient,
        medications=medications,
        lactation_report=lactation_report,
    )
