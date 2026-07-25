"""Clinical recommendations family — Family #13 producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.recommendation_contract import ClinicalRecommendation
from backend.services.recommendations.producer import produce_clinical_recommendations
from backend.services.recommendations.report import build_clinical_recommendations_report


def is_clinical_recommendations_family_finding(finding: Finding) -> bool:
    return False


def evaluate_clinical_recommendations(
    *,
    findings: list[Finding],
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    lactation_report: dict[str, Any] | None = None,
) -> tuple[list[ClinicalRecommendation], dict[str, Any]]:
    recommendations = produce_clinical_recommendations(
        findings,
        medications=medications,
        patient=patient,
        lactation_report=lactation_report,
    )
    report = build_clinical_recommendations_report(recommendations)
    return recommendations, report
