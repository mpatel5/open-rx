"""Family #13 clinical recommendations report builder."""

from __future__ import annotations

from typing import Any

from backend.services.recommendations.governance import build_governed_recommendations_report
from backend.models.recommendation_contract import ClinicalRecommendation, validate_clinical_recommendation


def build_clinical_recommendations_report(
    recommendations: list[ClinicalRecommendation],
) -> dict[str, Any]:
    validation_errors: dict[str, list[str]] = {}
    serialized: list[dict[str, Any]] = []
    for recommendation in recommendations:
        failures = validate_clinical_recommendation(recommendation)
        if failures:
            validation_errors[recommendation.id] = failures
        serialized.append(recommendation.to_dict())

    by_finding: dict[str, list[str]] = {}
    for recommendation in recommendations:
        for finding_id in recommendation.supporting_findings:
            by_finding.setdefault(finding_id, []).append(recommendation.id)

    return {
        "recommendation_count": len(recommendations),
        "recommendations": serialized,
        "by_finding": by_finding,
        "governed": build_governed_recommendations_report(recommendations),
        "metadata": {
            "status": "active",
            "producer": "clinical_intelligence",
            "family": "clinical_recommendations",
        },
        "validation_errors": validation_errors,
    }
