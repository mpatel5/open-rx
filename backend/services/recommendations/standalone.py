"""Family #13 enrichment for report builders outside the CI pipeline."""

from __future__ import annotations

from typing import Any

from backend.services.findings.adapters import adapt_medication_safety_report
from backend.services.recommendations.apply import apply_recommendations_to_safety_report
from backend.services.recommendations.producer import produce_clinical_recommendations


def apply_family13_to_safety_report(
    report: dict[str, Any],
    *,
    medications: list[dict[str, Any]] | None = None,
    patient: dict[str, Any] | None = None,
    lactation_report: dict[str, Any] | None = None,
) -> None:
    """Produce and attach Family #13 recommendations to a built safety report."""
    findings = adapt_medication_safety_report(report)
    recommendations = produce_clinical_recommendations(
        findings,
        medications=medications,
        patient=patient,
        lactation_report=lactation_report,
    )
    apply_recommendations_to_safety_report(
        report,
        recommendations,
        medications=medications,
        patient=patient,
    )
