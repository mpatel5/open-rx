"""Allergy finding family — sole producer for allergy conflicts and cautions."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.findings.adapters import adapt_allergy_report
from backend.services.clinical.allergy_detection import detect_allergy_conflicts

EMPTY_ALLERGY_REPORT: dict[str, Any] = {
    "allergy_conflict_count": 0,
    "allergy_caution_count": 0,
    "conflicts": [],
    "cautions": [],
    "allergies_evaluated": 0,
}


def evaluate_allergy_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce all allergy findings through Clinical Intelligence.

    This is the only authorized runtime producer for allergy findings.
    """
    allergies = patient.get("allergies") or []
    report = detect_allergy_conflicts(
        medications,
        allergies,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    findings = adapt_allergy_report(report)
    enriched: list[Finding] = []
    for finding in findings:
        extra = dict(finding.extra or {})
        explanation = FindingExplanation(
            why=finding.rationale or finding.recommendation,
            reasoning_steps=(
                "Normalize allergies",
                "Resolve Knowledge (DailyMed + MedlinePlus)",
                "Match allergen to medication",
                "Compare label and patient-education evidence",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "allergy"
        extra["producer"] = "clinical_intelligence"
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_allergy_report(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return allergy_report dict — convenience for non-finding consumers."""
    _, report = evaluate_allergy_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    return report


def findings_to_allergy_report(findings: list[Finding]) -> dict[str, Any]:
    """Rebuild allergy_report dict shape for downstream report services."""
    conflicts: list[dict[str, Any]] = []
    cautions: list[dict[str, Any]] = []
    for finding in findings:
        if finding.category != "allergy":
            continue
        entry = {
            "allergy": finding.rationale,
            "medication": finding.medication,
            "raw_name": finding.display_name,
            "severity": finding.severity,
            "recommendation": finding.recommendation,
            "match_type": finding.match_type,
            "reference_url": finding.reference_url or (finding.evidence[0].reference_url if finding.evidence else None),
            "source": finding.evidence[0].source if finding.evidence else None,
            "evidence_source": finding.evidence_source,
            "label_excerpt": (finding.extra or {}).get("label_excerpt"),
            "medlineplus_status": (finding.extra or {}).get("medlineplus_status"),
            "supporting_references": (finding.extra or {}).get("supporting_references") or [],
            "finding_id": finding.finding_id,
            "issue_id": finding.finding_id,
        }
        if (finding.extra or {}).get("allergy_caution"):
            cautions.append(entry)
        else:
            conflicts.append(entry)
    return {
        "allergy_conflict_count": len(conflicts),
        "allergy_caution_count": len(cautions),
        "conflicts": conflicts,
        "cautions": cautions,
        "allergies_evaluated": len(conflicts) + len(cautions),
        "coverage_note": (
            "Allergies evaluated via Clinical Intelligence "
            "(DailyMed label scan, MedlinePlus, RxNorm identity)."
        ),
    }
