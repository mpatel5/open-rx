"""Lactation medication guidance finding family — sole producer for lactation findings.

Medication prohibited for the patient → contraindications family (filtered from output).

Medication may be used, but breastfeeding must change, pause, or be monitored → this family.

Does NOT own pregnancy dosing or reproductive safety (category pregnancy).
"""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.findings.adapters import adapt_lactation_report
from backend.services.clinical.lactation_detection import (
    build_lactation_report,
    classify_guidance_scope,
    classify_guidance_theme,
    needs_review_interpretation,
)
from backend.services.knowledge.lactation_catalog import missing_breastfeeding_note

EMPTY_LACTATION_REPORT: dict[str, Any] = {
    "lactation_finding_count": 0,
    "overall_severity": "none",
    "findings": [],
    "patient_triggers_evaluated": [],
    "coverage_note": missing_breastfeeding_note(),
}


def is_lactation_guidance_family_finding(finding: Finding) -> bool:
    if finding.category == "lactation":
        return True
    if finding.engine in {"lactation", "lactation_guidance"}:
        return True
    legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
    if legacy_type == "lactation_safety":
        return True
    extra_family = str((finding.extra or {}).get("finding_family") or "")
    return extra_family == "lactation_guidance"


def evaluate_lactation_guidance_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce lactation guidance findings through Clinical Intelligence.

    This is the only authorized runtime producer for lactation guidance findings.
    """
    report = build_lactation_report(
        medications,
        patient,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    findings = adapt_lactation_report(report)
    enriched: list[Finding] = []
    for entry, finding in zip(report.get("findings") or [], findings):
        extra = dict(finding.extra or {})
        theme = classify_guidance_theme(entry)
        scope = classify_guidance_scope(entry)
        extra["guidance_theme"] = theme
        extra["guidance_scope"] = scope
        extra.setdefault("primary_source", entry.get("primary_source") or entry.get("match_type"))
        if entry.get("supporting_sources"):
            extra["supporting_sources"] = entry.get("supporting_sources")
        if entry.get("lactmed"):
            extra.setdefault("relative_infant_dose_percent", (entry["lactmed"] or {}).get("relative_infant_dose_percent"))
        if entry.get("rag"):
            extra.setdefault("rag", entry.get("rag"))
        if needs_review_interpretation(entry):
            extra["clinical_interpretation"] = "review"
            extra.setdefault(
                "why",
                "Lactation source guidance is narrative or conflicting; review before applying a precise directive.",
            )
        explanation = FindingExplanation(
            why=extra.get("why") or finding.recommendation,
            reasoning_steps=(
                "Normalize breastfeeding context",
                "Resolve lactation knowledge (RAG, DailyMed, LactMed, MotherToBaby)",
                "Match medication to lactation evidence",
                "Normalize breastfeeding-management recommendation",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "lactation_guidance"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("matched_condition", entry.get("matched_condition") or "breastfeeding")
        extra.setdefault("rule_id", entry.get("rule_id"))
        extra.setdefault("match_type", entry.get("match_type"))
        extra.setdefault("reference_url", entry.get("reference_url"))
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_lactation_guidance_report(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return lactation_report dict for downstream report consumers."""
    _, report = evaluate_lactation_guidance_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    return report
