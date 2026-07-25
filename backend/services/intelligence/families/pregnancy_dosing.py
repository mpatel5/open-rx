"""Pregnancy dose adjustment finding family — sole producer for pregnancy dose findings.

This family owns dose_adjustment_report["pregnancy_dose"] only.

It does NOT own:
- pregnancy_report / pregnancy_dose_report (reproductive safety from check_pregnancy_dosing)
- category "pregnancy" safety findings (MotherToBaby / DailyMed narrative)
- pure contraindications during pregnancy (contraindications family)

Contraindicated / avoid actions are filtered from dose output. The stage emits clinical
adjustments and evidence; Policy Engine owns severity, ranking, and presentation.
"""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.dosing.adjustments import build_pregnancy_dose_report
from backend.services.dosing.override_engine import evaluate_guideline_overrides
from backend.services.findings.adapters import adapt_pregnancy_dose_report

EMPTY_PREGNANCY_DOSE_REPORT: dict[str, Any] = {
    "adjustment_count": 0,
    "overall_severity": "none",
    "adjustments": [],
}

CONTRAINDICATION_OWNED_ACTIONS = frozenset({
    "contraindicated",
    "avoid",
    "avoid_or_tdm",
})

REVIEW_ACTIONS = frozenset({
    "review_label",
    "review",
    "monitor",
})


def is_contraindication_owned_pregnancy_action(adjustment: dict[str, Any]) -> bool:
    return str(adjustment.get("action") or "").lower() in CONTRAINDICATION_OWNED_ACTIONS


def is_pregnancy_dose_family_finding(finding: Finding) -> bool:
    """True for pregnancy dose-adjustment findings — excludes reproductive safety (category pregnancy)."""
    if finding.category == "pregnancy_dose":
        return True
    if finding.engine in {"pregnancy_dose_adjustment"}:
        return True
    legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
    if legacy_type == "pregnancy_dose_adjustment":
        return True
    extra_family = str((finding.extra or {}).get("finding_family") or "")
    if extra_family == "pregnancy_dose":
        return True
    return False


def is_pregnancy_safety_finding(finding: Finding) -> bool:
    """Reproductive safety narrative — not owned by this family."""
    if finding.category == "pregnancy":
        return True
    legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
    return legacy_type == "pregnancy_safety"


def _severity_rank(severities: list[str]) -> str:
    if "high" in severities:
        return "high"
    if "moderate" in severities:
        return "moderate"
    if severities:
        return "low"
    return "none"


def _filter_pregnancy_adjustments(adjustments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        adjustment
        for adjustment in adjustments
        if not is_contraindication_owned_pregnancy_action(adjustment)
    ]


def _finalize_pregnancy_report(report: dict[str, Any]) -> dict[str, Any]:
    adjustments = _filter_pregnancy_adjustments(list(report.get("adjustments") or []))
    severities = [str(item.get("severity") or "low") for item in adjustments]
    return {
        **report,
        "adjustments": adjustments,
        "adjustment_count": len(adjustments),
        "overall_severity": _severity_rank(severities),
    }


def evaluate_pregnancy_dose_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce pregnancy dose-adjustment findings through Clinical Intelligence.

    This is the only authorized runtime producer for pregnancy dose-adjustment findings.
    """
    override_sourced = evaluate_guideline_overrides(medications, patient, skip_rules_ensure=False)
    report = _finalize_pregnancy_report(
        build_pregnancy_dose_report(medications, patient, override_report=override_sourced),
    )
    findings = adapt_pregnancy_dose_report({"pregnancy_dose": report})
    enriched: list[Finding] = []
    for adjustment, finding in zip(report.get("adjustments") or [], findings):
        extra = dict(finding.extra or {})
        action = str(adjustment.get("action") or "").lower()
        if action in REVIEW_ACTIONS:
            extra["clinical_interpretation"] = "review"
            extra.setdefault(
                "why",
                "Pregnancy labeling mentions dosing but structured adjustment bands could not be extracted.",
            )
        trimester = adjustment.get("pregnancy_trimester") or patient.get("pregnancy_trimester")
        rationale = finding.rationale or "pregnancy"
        if trimester is not None:
            rationale = f"pregnancy trimester {trimester}"
        explanation = FindingExplanation(
            why=extra.get("why") or finding.recommendation,
            reasoning_steps=(
                "Normalize pregnancy context",
                "Resolve curated pregnancy dose rules",
                "Match medication and pregnancy state",
                "Emit dose, titration, switch, or monitoring recommendation",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "pregnancy_dose"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("action", adjustment.get("action"))
        extra.setdefault("pregnancy_trimester", trimester)
        extra.setdefault("rule_id", adjustment.get("rule_id"))
        extra.setdefault("reference_url", adjustment.get("reference_url"))
        extra.setdefault("guideline", adjustment.get("guideline"))
        if adjustment.get("label_excerpt"):
            extra.setdefault("label_excerpt", adjustment.get("label_excerpt"))
        finding.extra = extra
        finding.rationale = rationale
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_pregnancy_dose_report(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return pregnancy_dose block of dose_adjustment_report."""
    _, report = evaluate_pregnancy_dose_findings(patient=patient, medications=medications)
    return report
