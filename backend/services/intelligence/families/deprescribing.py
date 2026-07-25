"""Deprescribing finding family — sole producer for deprescribing findings."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.services.clinical.deprescribing_context import (
    build_deprescribing_context,
    findings_from_duplicate_therapy_report,
)
from backend.services.clinical.deprescribing_production import (
    DeprescribingProductionResult,
    build_deprescribing_production,
    catalog_rule_dict_by_id,
)
from backend.services.clinical.deprescribing_synthesis import synthesize_deprescribing_candidates
from backend.services.findings.adapters import adapt_deprescribing_report
from backend.services.findings.emitter import emit_catalog_rule_finding
from backend.services.knowledge.deprescribing_catalog import (
    deprescribing_coverage_note,
    load_deprescribing_catalog,
)

EMPTY_DEPRESCRIBING_REPORT: dict[str, Any] = {
    "deprescribing_finding_count": 0,
    "overall_severity": "none",
    "findings": [],
    "recommendations": [],
    "metadata": {
        "status": "wired",
        "producer": "clinical_intelligence",
    },
    "coverage_note": deprescribing_coverage_note(),
}


def is_deprescribing_family_finding(finding: Finding) -> bool:
    extra_family = str((finding.extra or {}).get("finding_family") or "")
    if extra_family == "deprescribing":
        return True
    if finding.category == "deprescribing":
        return True
    if finding.engine in {"clinical_intelligence", "deprescribing"} and finding.category == "deprescribing":
        return True
    legacy_type = str((finding.extra or {}).get("legacy_finding_type") or finding.legacy_finding_type or "")
    return legacy_type == "deprescribing"


def _overall_severity(findings: list[dict[str, Any]]) -> str:
    severities = [item.get("severity", "low") for item in findings]
    if "high" in severities:
        return "high"
    if "moderate" in severities:
        return "moderate"
    if findings:
        return "low"
    return "none"


def _materialize_report_entries(
    production: DeprescribingProductionResult,
    *,
    catalog: dict[str, Any],
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for candidate in production.candidates:
        rule = catalog_rule_dict_by_id(catalog, candidate.catalog_rule_id)
        if rule is None:
            continue
        legacy = emit_catalog_rule_finding(
            category="deprescribing",
            rule=rule,
            catalog=catalog,
            engine="clinical_intelligence",
            match_type="deprescribing_rule",
            recommendation=rule.get("recommendation") or "",
            rationale=rule.get("reason") or "",
            medications=list(candidate.medication_names),
            legacy_fields={
                "rule_type": "deprescribing",
                "action": rule.get("action", "deprescribe"),
                "source": rule.get("source", "Deprescribing catalog"),
            },
            extra={
                "action": rule.get("action", "deprescribe"),
                "rule_type": "deprescribing",
                "finding_family": "deprescribing",
                "producer": "clinical_intelligence",
                "supporting_finding_ids": list(candidate.supporting_finding_ids),
                "supporting_families": list(candidate.supporting_families),
                "independence_reason": candidate.independence_reason,
                "upstream_evidence_only": candidate.independence_reason is None,
            },
        )
        entries.append(legacy)
    return entries


def build_deprescribing_report_from_production(
    production: DeprescribingProductionResult,
) -> dict[str, Any]:
    catalog = load_deprescribing_catalog()
    findings = _materialize_report_entries(production, catalog=catalog)
    return {
        "deprescribing_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": findings,
        "recommendations": [],
        "metadata": {
            "status": "active",
            "producer": "clinical_intelligence",
        },
        "coverage_note": deprescribing_coverage_note(),
    }


def _enrich_findings(
    findings: list[Finding],
    report_entries: list[dict[str, Any]],
    production: DeprescribingProductionResult,
) -> list[Finding]:
    candidate_by_rule = {candidate.catalog_rule_id: candidate for candidate in production.candidates}
    enriched: list[Finding] = []
    for entry, finding in zip(report_entries, findings):
        candidate = candidate_by_rule.get(str(entry.get("rule_id")))
        extra = dict(finding.extra or {})
        explanation = FindingExplanation(
            why=extra.get("why") or finding.recommendation,
            reasoning_steps=(
                "Normalize deprescribing context from upstream CI findings",
                "Synthesize deprescribing candidates without rediscovering source rules",
                "Attribute curated deprescribing catalog rules to candidate evidence",
                "Materialize deprescribing report and findings through Clinical Intelligence",
            ),
        )
        extra.update(explanation.to_extra())
        extra["finding_family"] = "deprescribing"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("action", entry.get("action"))
        extra.setdefault("rule_id", entry.get("rule_id"))
        extra.setdefault("match_type", entry.get("match_type"))
        extra.setdefault("reference_url", entry.get("reference_url"))
        if candidate is not None:
            extra["supporting_finding_ids"] = list(candidate.supporting_finding_ids)
            extra["supporting_families"] = list(candidate.supporting_families)
            extra["independence_reason"] = candidate.independence_reason
            extra["upstream_evidence_only"] = candidate.independence_reason is None
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        enriched.append(finding)
    return enriched


def evaluate_deprescribing_findings(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    upstream_findings: list[Finding] | None = None,
    duplicate_therapy_report: dict[str, Any] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    combined_upstream = list(upstream_findings or [])
    combined_upstream.extend(findings_from_duplicate_therapy_report(duplicate_therapy_report))
    context = build_deprescribing_context(
        medications=medications,
        findings=combined_upstream,
        patient=patient,
    )
    synthesis = synthesize_deprescribing_candidates(context)
    production = build_deprescribing_production(
        context,
        synthesis,
        medications=medications or [],
        patient=patient,
        risk_calculators=risk_calculators,
    )
    report = build_deprescribing_report_from_production(production)
    findings = adapt_deprescribing_report(report)
    enriched = _enrich_findings(findings, report.get("findings") or [], production)
    return enriched, report


def build_deprescribing_report(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    upstream_findings: list[Finding] | None = None,
    duplicate_therapy_report: dict[str, Any] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _, report = evaluate_deprescribing_findings(
        patient=patient,
        medications=medications,
        upstream_findings=upstream_findings,
        duplicate_therapy_report=duplicate_therapy_report,
        risk_calculators=risk_calculators,
    )
    return report
