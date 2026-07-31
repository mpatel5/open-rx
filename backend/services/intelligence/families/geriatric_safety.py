"""Geriatric safety finding family — sole producer for geriatric safety findings.

Owns Beers, STOPP, START, FDA geriatric label warnings, burden, and polypharmacy heuristics.
Deprescribing may consume these findings but must not independently reproduce geriatric detection.
"""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.findings.adapters import adapt_geriatric_safety_report
from backend.services.clinical.geriatric_detection import build_geriatric_safety_report
from backend.services.knowledge.geriatric_catalog import geriatric_coverage_note

EMPTY_GERIATRIC_SAFETY_REPORT: dict[str, Any] = {
    "geriatric_safety_finding_count": 0,
    "overall_severity": "none",
    "findings": [],
    "eligible": False,
    "coverage_note": geriatric_coverage_note(),
}


def is_geriatric_safety_family_finding(finding: Finding) -> bool:
    extra_family = str((finding.extra or {}).get("finding_family") or "")
    if extra_family == "geriatric_safety":
        return True
    if finding.category == "geriatric_safety":
        return True
    if finding.engine in {"geriatric_safety"}:
        return True
    legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
    return legacy_type == "geriatric_safety"


def evaluate_geriatric_safety_findings(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dose_adjustment_report: dict[str, Any] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    """
    Produce geriatric safety findings through Clinical Intelligence.

    This is the only authorized runtime producer for geriatric safety findings.
    """
    report = build_geriatric_safety_report(
        medications,
        patient,
        dose_adjustment_report=dose_adjustment_report,
        risk_calculators=risk_calculators,
    )
    findings = adapt_geriatric_safety_report(report)
    enriched: list[Finding] = []
    for entry, finding in zip(report.get("findings") or [], findings):
        extra = dict(finding.extra or {})
        explanation = FindingExplanation(
            why=extra.get("why") or finding.recommendation,
            reasoning_steps=(
                "Normalize geriatric patient context",
                "Resolve Beers, STOPP, START, and burden catalogs",
                "Match medication regimen to geriatric safety rules",
                "Attach FDA geriatric label dose-limit findings when present",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "geriatric_safety"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("criterion", entry.get("criterion"))
        extra.setdefault("action", entry.get("action"))
        extra.setdefault("rule_id", entry.get("rule_id"))
        extra.setdefault("match_type", entry.get("match_type"))
        extra.setdefault("reference_url", entry.get("reference_url"))
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched, report


def evaluate_geriatric_safety_report(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dose_adjustment_report: dict[str, Any] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return geriatric_safety_report dict for downstream report consumers."""
    _, report = evaluate_geriatric_safety_findings(
        patient=patient,
        medications=medications,
        dose_adjustment_report=dose_adjustment_report,
        risk_calculators=risk_calculators,
    )
    return report
