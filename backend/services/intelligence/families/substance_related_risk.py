"""Substance-related medication risk finding family — governed criteria only."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.knowledge.substance_related_risk.evaluator import (
    evaluate_substance_related_risk_criteria,
)

EMPTY_SUBSTANCE_RELATED_RISK_REPORT: dict[str, Any] = {
    "finding_count": 0,
    "overall_severity": "none",
    "findings": [],
    "metadata": {
        "status": "wired",
        "producer": "clinical_intelligence",
        "family": "substance_related_risk",
    },
}


def is_substance_related_risk_family_finding(finding: Finding) -> bool:
    extra_family = str((finding.extra or {}).get("finding_family") or "")
    if extra_family == "substance_related_risk":
        return True
    if finding.category in {
        "substance_related_risk",
        "substance_combination_safety",
        "substance_medication_safety",
    }:
        return finding.engine == "clinical_intelligence"
    return False


def _overall_severity(findings: list[Finding]) -> str:
    severities = [finding.severity for finding in findings]
    if "high" in severities:
        return "high"
    if "moderate" in severities:
        return "moderate"
    if findings:
        return "low"
    return "none"


def _enrich_findings(findings: list[Finding]) -> list[Finding]:
    enriched: list[Finding] = []
    for finding in findings:
        extra = dict(finding.extra or {})
        explanation = FindingExplanation(
            why=extra.get("why") or finding.rationale,
            reasoning_steps=(
                "Normalize medications and reported substances into exposures",
                "Resolve governed entity group membership from active snapshot",
                "Evaluate source-defined trigger_expression trees",
                "Apply source-defined risk modifiers and attach evidence",
                "Emit combination safety findings through Clinical Intelligence",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "substance_related_risk"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("finding_kind", "combination_safety")
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched


def build_substance_related_risk_report(findings: list[Finding]) -> dict[str, Any]:
    report_findings = [
        {
            "finding_id": finding.finding_id,
            "severity": finding.severity,
            "category": finding.category,
            "headline": finding.headline_value(),
            "rationale": finding.rationale,
            "recommendation": finding.recommendation,
            "medications": finding.medications,
            "extra": finding.extra,
        }
        for finding in findings
    ]
    return {
        "finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": report_findings,
        "metadata": {
            "status": "active" if findings else "no_findings",
            "producer": "clinical_intelligence",
            "family": "substance_related_risk",
        },
    }


def evaluate_substance_related_risk_findings(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    findings = evaluate_substance_related_risk_criteria(
        patient=patient,
        medications=medications,
        risk_calculators=risk_calculators,
    )
    enriched = _enrich_findings(findings)
    return enriched, build_substance_related_risk_report(enriched)
