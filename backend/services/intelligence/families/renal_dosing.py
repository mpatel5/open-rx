"""Renal dose adjustment finding family — sole producer for renal dosing findings.

Contraindicated / avoid actions are owned by the contraindication family and are
filtered from renal output. The stage emits clinical adjustments and evidence;
Policy Engine owns severity, ranking, and presentation.
"""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.dosing.adjustments import build_renal_dose_report
from backend.services.dosing.calculators import enrich_patient_renal_labs
from backend.services.dosing.label_engine import evaluate_label_dose_rules
from backend.services.findings.adapters import adapt_renal_dose_report

EMPTY_RENAL_DOSE_REPORT: dict[str, Any] = {
    "adjustment_count": 0,
    "overall_severity": "none",
    "adjustments": [],
    "renal_function": {},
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


def is_contraindication_owned_renal_action(adjustment: dict[str, Any]) -> bool:
    return str(adjustment.get("action") or "").lower() in CONTRAINDICATION_OWNED_ACTIONS


def is_renal_dose_family_finding(finding: Finding) -> bool:
    if finding.category == "renal_dose":
        return True
    if finding.engine in {"renal_dosing", "label_engine"}:
        return True
    legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
    if legacy_type in {"renal_dose_adjustment", "renal_impairment"}:
        return True
    return False


def _severity_rank(severities: list[str]) -> str:
    if "high" in severities:
        return "high"
    if "moderate" in severities:
        return "moderate"
    if severities:
        return "low"
    return "none"


def _filter_renal_adjustments(adjustments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop contraindication-owned actions — those belong to the contraindication family."""
    return [
        adjustment
        for adjustment in adjustments
        if not is_contraindication_owned_renal_action(adjustment)
    ]


def _finalize_renal_report(report: dict[str, Any]) -> dict[str, Any]:
    adjustments = _filter_renal_adjustments(list(report.get("adjustments") or []))
    severities = [str(item.get("severity") or "low") for item in adjustments]
    return {
        **report,
        "adjustments": adjustments,
        "adjustment_count": len(adjustments),
        "overall_severity": _severity_rank(severities),
    }


def evaluate_renal_dose_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce renal dose-adjustment findings through Clinical Intelligence.

    This is the only authorized runtime producer for renal dose-adjustment findings.
    """
    calculators_patient = enrich_patient_renal_labs(dict(patient))
    label_sourced = evaluate_label_dose_rules(
        medications,
        calculators_patient,
        skip_rules_ensure=False,
        skip_patient_enrich=True,
        skip_renal_reconciliation=True,
    )
    report = _finalize_renal_report(
        build_renal_dose_report(medications, calculators_patient, label_report=label_sourced),
    )
    findings = adapt_renal_dose_report({"renal": report})
    enriched: list[Finding] = []
    for adjustment, finding in zip(report.get("adjustments") or [], findings):
        extra = dict(finding.extra or {})
        action = str(adjustment.get("action") or "").lower()
        if action in REVIEW_ACTIONS:
            extra["clinical_interpretation"] = "review"
            extra.setdefault(
                "why",
                "FDA label mentions renal dosing but structured dose bands could not be extracted.",
            )
        explanation = FindingExplanation(
            why=extra.get("why") or finding.rationale or finding.recommendation,
            reasoning_steps=(
                "Normalize patient renal function",
                "Resolve renal dosing knowledge (DailyMed SPL rules)",
                "Match patient renal state to dosing criteria",
                "Compare documented regimen to label recommendation",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "renal_dose"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("action", adjustment.get("action"))
        extra.setdefault("metric_used", adjustment.get("metric_used"))
        extra.setdefault("renal_value", adjustment.get("renal_value"))
        extra.setdefault("rule_id", adjustment.get("rule_id"))
        extra.setdefault("reference_url", adjustment.get("reference_url"))
        if adjustment.get("fda_dailymed_excerpt"):
            extra.setdefault("fda_dailymed_excerpt", adjustment.get("fda_dailymed_excerpt"))
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_renal_dose_report(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return renal block of dose_adjustment_report — convenience for non-finding consumers."""
    _, report = evaluate_renal_dose_findings(patient=patient, medications=medications)
    return report
