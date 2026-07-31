"""Contraindication finding family — sole producer for all contraindication findings."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.findings.adapters import adapt_contraindication_report
from backend.services.clinical.contraindication_detection import detect_contraindications

EMPTY_CONTRAINDICATION_REPORT: dict[str, Any] = {
    "contraindication_count": 0,
    "overall_severity": "none",
    "contraindications": [],
    "patient_triggers_evaluated": [],
}

GOVERNED_CONTRAINDICATION_CRITERION_IDS = frozenset({
    "crit_ace_inhibitor_pregnancy",
    "crit_ci_arb_pregnancy",
    "crit_thiazide_anuria",
    "crit_metformin_egfr30",
})

RULE_TO_CRITERION_ID = {
    "ace_inhibitor_pregnancy": "crit_ace_inhibitor_pregnancy",
    "arb_pregnancy": "crit_ci_arb_pregnancy",
    "thiazide_anuria": "crit_thiazide_anuria",
    "metformin_severe_renal": "crit_metformin_egfr30",
}


def is_contraindication_family_finding(finding: Finding) -> bool:
    """True for contraindication findings — excludes pregnancy dosing and lactation."""
    if finding.finding_id in GOVERNED_CONTRAINDICATION_CRITERION_IDS:
        return True
    criterion_id = (finding.extra or {}).get("structured_criterion_id")
    if criterion_id in GOVERNED_CONTRAINDICATION_CRITERION_IDS:
        return True
    if finding.category == "contraindication":
        return True
    if finding.engine in {"contraindications", "contraindication"}:
        return True
    if finding.category == "pregnancy":
        extra_family = str((finding.extra or {}).get("finding_family") or "")
        if extra_family == "reproductive_safety":
            return False
        if extra_family == "contraindication":
            return True
        if finding.engine in {"pregnancy_dosing", "reproductive_safety"}:
            return False
        legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
        if legacy_type == "pregnancy_safety":
            return False
        matched = str((finding.extra or {}).get("matched_condition") or "").lower()
        return matched == "pregnancy" or matched.startswith("pregnancy")
    return False


def evaluate_contraindication_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce all contraindication findings through Clinical Intelligence.

    This is the only authorized runtime producer for contraindication findings.
    """
    report = detect_contraindications(
        medications,
        patient,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    entries = report.get("contraindications") or []
    findings = adapt_contraindication_report(report)
    enriched: list[Finding] = []
    for entry, finding in zip(entries, findings):
        extra = dict(finding.extra or {})
        rule_id = entry.get("rule_id")
        if not rule_id:
            for evidence in entry.get("evidence") or []:
                if evidence.get("rule_id"):
                    rule_id = str(evidence["rule_id"])
                    break
        if rule_id:
            finding.rule_id = rule_id
        matched_condition = entry.get("matched_condition")
        if matched_condition:
            extra["matched_condition"] = matched_condition
        criterion_id = RULE_TO_CRITERION_ID.get(rule_id or "")
        if criterion_id:
            finding.finding_id = criterion_id
            extra["structured_criterion_id"] = criterion_id
        explanation = FindingExplanation(
            why=finding.rationale or finding.recommendation,
            reasoning_steps=(
                "Normalize patient context",
                "Resolve Knowledge (DailyMed label sections)",
                "Match medication to contraindication trigger",
                "Compare label evidence to patient state",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "contraindication"
        extra["producer"] = "clinical_intelligence"
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_contraindication_report(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return contraindication_report dict — convenience for non-finding consumers."""
    _, report = evaluate_contraindication_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    return report
