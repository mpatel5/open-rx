"""Guideline gaps finding family — sole producer for guideline_gap / guideline_optimization."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.reference_db import load_guideline_optimizer_rules_catalog
from backend.services.clinical.guideline_gaps_production import (
    GuidelineGapsProductionResult,
    build_guideline_gaps_production,
)
from backend.services.findings.adapters import adapt_guideline_gap_report


EMPTY_GUIDELINE_GAPS_REPORT: dict[str, Any] = {
    "guideline_finding_count": 0,
    "overall_severity": "none",
    "findings": [],
    "active_route_count": 0,
    "metadata": {
        "status": "wired",
        "producer": "clinical_intelligence",
    },
}


def is_guideline_gaps_family_finding(finding: Finding) -> bool:
    extra_family = str((finding.extra or {}).get("finding_family") or "")
    if extra_family == "guideline_gaps":
        return True
    if finding.category in {"guideline_gap", "guideline_optimization"}:
        if finding.engine == "clinical_intelligence":
            return True
        legacy_type = str(
            (finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or ""
        )
        return legacy_type in {"guideline_gap", "guideline_optimization"}
    return False


def _overall_severity(findings: list[dict[str, Any]]) -> str:
    severities = [item.get("severity", "low") for item in findings]
    if "high" in severities:
        return "high"
    if "moderate" in severities:
        return "moderate"
    if findings:
        return "low"
    return "none"


def _enrich_findings(
    findings: list[Finding],
    report_entries: list[dict[str, Any]],
    production: GuidelineGapsProductionResult,
) -> list[Finding]:
    enriched: list[Finding] = []
    for entry, finding in zip(report_entries, findings):
        extra = dict(finding.extra or {})
        explanation = FindingExplanation(
            why=extra.get("why") or finding.recommendation,
            reasoning_steps=(
                "Resolve active guideline routes from patient conditions",
                "Retrieve condition-routed guideline evidence from the indexed corpus",
                "Compare regimen and patient context against curated optimizer rules",
                "Emit guideline gap and optimization findings through Clinical Intelligence",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "guideline_gaps"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("rule_id", entry.get("rule_id"))
        extra.setdefault("route_id", entry.get("route_id"))
        extra.setdefault("rule_type", entry.get("rule_type"))
        extra.setdefault("match_type", entry.get("match_type"))
        extra.setdefault("reference_url", entry.get("reference_url"))
        extra["active_route_count"] = len(production.active_route_ids)
        extra["rag_routing_mode"] = production.rag_routing_mode
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched


def build_guideline_gaps_report_from_production(
    production: GuidelineGapsProductionResult,
) -> dict[str, Any]:
    findings = list(production.findings)
    catalog = load_guideline_optimizer_rules_catalog()
    return {
        "guideline_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": findings,
        "active_route_count": len(production.active_route_ids),
        "guideline_evidence": production.guideline_evidence,
        "guideline_routes": production.guideline_routes,
        "guideline_recommendations": production.guideline_recommendations,
        "rag_routing_mode": production.rag_routing_mode,
        "guideline_optimizer": {
            "status": "enabled" if findings else "no_findings",
            "rules_evaluated": len(catalog.get("rules") or []),
            "active_route_count": len(production.active_route_ids),
        },
        "governed_runtime": production.governed_runtime,
        "metadata": {
            "status": "active",
            "producer": "clinical_intelligence",
        },
    }


def evaluate_guideline_gaps_findings(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    active_routes: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    production = build_guideline_gaps_production(
        medications or [],
        patient,
        active_routes=active_routes,
        risk_calculators=risk_calculators,
    )
    report = build_guideline_gaps_report_from_production(production)
    findings = adapt_guideline_gap_report(report)
    enriched = _enrich_findings(findings, report.get("findings") or [], production)
    return enriched, report


def build_guideline_gaps_report(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    active_routes: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _, report = evaluate_guideline_gaps_findings(
        patient=patient,
        medications=medications,
        active_routes=active_routes,
        risk_calculators=risk_calculators,
    )
    return report


def merge_guideline_context_with_ci_report(
    guideline_context: dict[str, Any] | None,
    guideline_gaps_report: dict[str, Any] | None,
) -> dict[str, Any]:
    """Attach CI-produced optimizer findings and RAG metadata to the guideline report."""
    merged = dict(guideline_context or {})
    ci_report = dict(guideline_gaps_report or {})
    merged.update({
        "findings": ci_report.get("findings") or [],
        "guideline_finding_count": ci_report.get("guideline_finding_count", 0),
        "overall_severity": ci_report.get("overall_severity", merged.get("overall_severity", "none")),
        "guideline_evidence": ci_report.get("guideline_evidence") or merged.get("guideline_evidence") or [],
        "guideline_routes": ci_report.get("guideline_routes") or merged.get("guideline_routes") or [],
        "guideline_recommendations": ci_report.get("guideline_recommendations")
        or merged.get("guideline_recommendations")
        or {"recommendation_count": 0, "recommendations": [], "by_route": {}},
        "rag_routing_mode": ci_report.get("rag_routing_mode", merged.get("rag_routing_mode")),
        "guideline_optimizer": ci_report.get("guideline_optimizer") or merged.get("guideline_optimizer"),
        "active_route_count": ci_report.get("active_route_count", merged.get("active_route_count", 0)),
    })
    return merged
