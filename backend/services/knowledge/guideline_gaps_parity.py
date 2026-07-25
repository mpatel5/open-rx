"""Parity comparison between legacy optimizer output and CI Guideline Gaps."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.findings.adapters import adapt_guideline_gap_report
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules


def legacy_reference_findings(
    *,
    medications: list[dict[str, Any]],
    patient: dict[str, Any] | None,
    conditions: list[str] | None = None,
    active_routes: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> list[Finding]:
    """Reference path: optimizer rules + adapter (pre-CI retirement)."""
    patient = patient or {}
    conditions = conditions or [item for item in (patient.get("conditions") or []) if item]
    routes = list(active_routes or resolve_active_routes(conditions, patient))
    route_ids = {route["route_id"] for route in routes}
    raw = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators=risk_calculators,
    )
    return adapt_guideline_gap_report({"findings": raw})


def _finding_signature(finding: Finding) -> dict[str, Any]:
    extra = finding.extra or {}
    return {
        "rule_id": finding.rule_id or extra.get("rule_id"),
        "category": finding.category,
        "severity": finding.severity,
        "recommendation": (finding.recommendation or "").strip(),
        "rationale": (finding.rationale or "").strip(),
        "medications": tuple(sorted(finding.medications or [])),
        "reference_url": finding.reference_url or extra.get("reference_url"),
        "rule_type": extra.get("rule_type"),
        "route_id": extra.get("route_id"),
        "document_id": extra.get("document_id"),
    }


def compare_guideline_gaps_parity(
    *,
    legacy_findings: list[Finding],
    ci_findings: list[Finding],
) -> dict[str, Any]:
    """Compare legacy reference findings with CI Guideline Gaps output."""
    legacy_by_rule = {
        str(item.rule_id or (item.extra or {}).get("rule_id")): item
        for item in legacy_findings
    }
    ci_by_rule = {
        str(item.rule_id or (item.extra or {}).get("rule_id")): item
        for item in ci_findings
    }

    gaps: list[str] = []
    legacy_ids = set(legacy_by_rule)
    ci_ids = set(ci_by_rule)

    if legacy_ids != ci_ids:
        gaps.append(
            f"rule_id_mismatch legacy={sorted(legacy_ids)} ci={sorted(ci_ids)}",
        )

    content_matches = 0
    for rule_id in sorted(legacy_ids & ci_ids):
        legacy_sig = _finding_signature(legacy_by_rule[rule_id])
        ci_sig = _finding_signature(ci_by_rule[rule_id])
        for field in ("category", "severity", "recommendation", "rationale", "rule_type", "route_id"):
            if legacy_sig.get(field) != ci_sig.get(field):
                gaps.append(f"{rule_id}:{field}_mismatch")
        if legacy_sig.get("medications") != ci_sig.get("medications"):
            gaps.append(f"{rule_id}:medications_mismatch")
        else:
            content_matches += 1

    return {
        "legacy_count": len(legacy_findings),
        "ci_count": len(ci_findings),
        "legacy_rule_ids": sorted(legacy_ids),
        "ci_rule_ids": sorted(ci_ids),
        "parity": not gaps,
        "content_matches": content_matches,
        "gaps": gaps,
    }
