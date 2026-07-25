"""Hepatic dose adjustment finding family — sole producer for hepatic dosing findings.

Contraindicated / avoid actions are owned by the contraindication family and are
filtered from hepatic output. The stage emits clinical adjustments and evidence;
Policy Engine owns severity, ranking, and presentation.
"""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.dosing.adjustments import (
    build_hepatic_dose_report,
    build_hepatic_override_report,
)
from backend.services.dosing.label_engine import evaluate_label_dose_rules
from backend.services.dosing.override_engine import evaluate_guideline_overrides
from backend.services.findings.adapters import adapt_hepatic_dose_report
from backend.services.reports.hepatic_dosing import _hepatic_adjustments

EMPTY_HEPATIC_DOSE_REPORT: dict[str, Any] = {
    "adjustment_count": 0,
    "overall_severity": "none",
    "adjustments": [],
}

EMPTY_HEPATIC_OVERRIDE_REPORT: dict[str, Any] = {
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


def is_contraindication_owned_hepatic_action(adjustment: dict[str, Any]) -> bool:
    return str(adjustment.get("action") or "").lower() in CONTRAINDICATION_OWNED_ACTIONS


def is_hepatic_dose_family_finding(finding: Finding) -> bool:
    if finding.category == "hepatic_dose":
        return True
    if finding.engine in {"hepatic_dosing", "label_engine"}:
        return True
    legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
    if legacy_type in {"hepatic_dose_adjustment", "hepatic_impairment"}:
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


def _filter_hepatic_adjustments(adjustments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop contraindication-owned actions — those belong to the contraindication family."""
    return [
        adjustment
        for adjustment in adjustments
        if not is_contraindication_owned_hepatic_action(adjustment)
    ]


def _finalize_hepatic_report(report: dict[str, Any]) -> dict[str, Any]:
    adjustments = _filter_hepatic_adjustments(list(report.get("adjustments") or []))
    severities = [str(item.get("severity") or "low") for item in adjustments]
    return {
        **report,
        "adjustments": adjustments,
        "adjustment_count": len(adjustments),
        "overall_severity": _severity_rank(severities),
    }


def evaluate_hepatic_dose_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> tuple[list[Finding], dict[str, Any], dict[str, Any]]:
    """
    Produce hepatic dose-adjustment findings through Clinical Intelligence.

    This is the only authorized runtime producer for hepatic dose-adjustment findings.
    """
    label_sourced = evaluate_label_dose_rules(
        medications,
        patient,
        skip_rules_ensure=False,
        skip_patient_enrich=True,
        skip_renal_reconciliation=True,
    )
    hepatic_report = _finalize_hepatic_report(
        build_hepatic_dose_report(medications, patient, label_report=label_sourced),
    )

    override_sourced = evaluate_guideline_overrides(medications, patient, skip_rules_ensure=False)
    hepatic_override_report = _finalize_hepatic_report(
        build_hepatic_override_report(medications, patient, override_report=override_sourced),
    )

    dose_shape = {
        "hepatic": hepatic_report,
        "hepatic_override": hepatic_override_report,
    }
    adjustments = _hepatic_adjustments(dose_shape)
    findings = adapt_hepatic_dose_report(dose_shape)
    enriched: list[Finding] = []
    for adjustment, finding in zip(adjustments, findings):
        extra = dict(finding.extra or {})
        action = str(adjustment.get("action") or "").lower()
        if action in REVIEW_ACTIONS:
            extra["clinical_interpretation"] = "review"
            extra.setdefault(
                "why",
                "FDA label mentions hepatic dosing but structured dose bands could not be extracted.",
            )
        explanation = FindingExplanation(
            why=extra.get("why") or finding.rationale or finding.recommendation,
            reasoning_steps=(
                "Normalize patient hepatic function",
                "Resolve hepatic dosing knowledge (DailyMed SPL + curated overrides)",
                "Match Child-Pugh class or hepatic severity to dosing criteria",
                "Compare documented regimen to label/override recommendation",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "hepatic_dose"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("action", adjustment.get("action"))
        extra.setdefault("child_pugh_class", adjustment.get("child_pugh_class"))
        extra.setdefault("hepatic_severity", adjustment.get("hepatic_severity"))
        extra.setdefault("rule_id", adjustment.get("rule_id"))
        extra.setdefault("reference_url", adjustment.get("reference_url"))
        extra.setdefault("source_family", adjustment.get("source_family"))
        if adjustment.get("fda_dailymed_excerpt"):
            extra.setdefault("fda_dailymed_excerpt", adjustment.get("fda_dailymed_excerpt"))
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, hepatic_report, hepatic_override_report


def evaluate_hepatic_dose_reports(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return hepatic + hepatic_override blocks for dose_adjustment_report consumers."""
    _, hepatic_report, hepatic_override_report = evaluate_hepatic_dose_findings(
        patient=patient,
        medications=medications,
    )
    return {
        "hepatic": hepatic_report,
        "hepatic_override": hepatic_override_report,
    }
