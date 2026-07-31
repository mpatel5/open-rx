"""Reproductive safety finding family — sole producer for fetal-risk narrative findings.

This family owns pregnancy_report / pregnancy_dose_report API payloads (reproductive safety).

It does NOT own:
- dose_adjustment_report["pregnancy_dose"] (pregnancy_dose family)
- pure contraindications during pregnancy (contraindications family)
- breastfeeding management (lactation_guidance family)
"""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.findings.adapters import adapt_pregnancy_report
from backend.services.clinical.reproductive_safety_detection import build_reproductive_safety_report
from backend.services.knowledge.reproductive_safety_catalog import reproductive_safety_coverage_note

EMPTY_REPRODUCTIVE_SAFETY_REPORT: dict[str, Any] = {
    "pregnancy_dose_finding_count": 0,
    "overall_severity": "none",
    "findings": [],
    "patient_triggers_evaluated": [],
    "coverage_note": reproductive_safety_coverage_note(),
}


def is_reproductive_safety_family_finding(finding: Finding) -> bool:
    extra = finding.extra or {}
    extra_family = str(extra.get("finding_family") or "")
    if extra_family == "reproductive_safety":
        return True
    if extra_family in {"contraindication", "pregnancy_dose"}:
        return False
    legacy_type = str(extra.get("legacy_finding_type") or finding.legacy_finding_type or "")
    if legacy_type == "pregnancy_safety":
        return True
    if finding.engine in {"pregnancy_dosing", "reproductive_safety"}:
        return True
    return False


def evaluate_reproductive_safety_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce reproductive safety findings through Clinical Intelligence.

    This is the only authorized runtime producer for reproductive safety findings.
    """
    report = build_reproductive_safety_report(
        medications,
        patient,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    findings = adapt_pregnancy_report(report)
    enriched: list[Finding] = []
    for entry, finding in zip(report.get("findings") or [], findings):
        extra = dict(finding.extra or {})
        extra.setdefault("primary_source", entry.get("primary_source") or entry.get("match_type"))
        if entry.get("display_copy_source"):
            extra["display_copy_source"] = entry.get("display_copy_source")
        if entry.get("display_copy_strength") is not None:
            extra["display_copy_strength"] = entry.get("display_copy_strength")
        if entry.get("supporting_sources"):
            extra["supporting_sources"] = entry.get("supporting_sources")
        if entry.get("dailymed"):
            extra.setdefault("dailymed", entry.get("dailymed"))
        if entry.get("mothertobaby"):
            extra.setdefault("mothertobaby", entry.get("mothertobaby"))
        if entry.get("medlineplus"):
            extra.setdefault("medlineplus", entry.get("medlineplus"))
        if entry.get("rag"):
            extra.setdefault("rag", entry.get("rag"))
        explanation = FindingExplanation(
            why=extra.get("why") or finding.recommendation,
            reasoning_steps=(
                "Normalize pregnancy context",
                "Resolve reproductive evidence (DailyMed, MotherToBaby, MedlinePlus, RAG)",
                "Match medication to pregnancy exposure signals",
                "Select strongest patient-facing warning copy",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "reproductive_safety"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("matched_condition", entry.get("matched_condition") or "pregnancy")
        extra.setdefault("rule_id", entry.get("rule_id"))
        extra.setdefault("match_type", entry.get("match_type"))
        extra.setdefault("reference_url", entry.get("reference_url"))
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_reproductive_safety_report(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return pregnancy_report dict for downstream report consumers."""
    _, report = evaluate_reproductive_safety_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    return report
