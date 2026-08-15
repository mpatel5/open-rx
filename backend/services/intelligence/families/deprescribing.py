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
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria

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
                "Synthesize deprescribing candidates from evidence-backed upstream findings",
                "Attribute governed deprescribing criteria when available",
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


def _report_entry_from_governed_finding(finding: Finding) -> dict[str, Any]:
    criterion_id = str(
        (finding.extra or {}).get("structured_criterion_id")
        or finding.finding_id
        or finding.rule_id
        or "deprescribing"
    )
    medications = list(finding.medications or [])
    if not medications and finding.medication:
        medications = [finding.medication]
    return {
        "rule_id": criterion_id,
        "severity": finding.severity,
        "action": (finding.extra or {}).get("action") or "deprescribe",
        "reason": finding.rationale or (finding.extra or {}).get("source_language") or "",
        "recommendation": finding.recommendation or (finding.extra or {}).get("source_action") or "",
        "matched_medications": medications,
        "match_type": finding.match_type or "structured_criterion",
        "source": (finding.evidence[0].source if finding.evidence else "Governed knowledge snapshot"),
        "reference_url": finding.reference_url,
        "evidence": finding.evidence_dicts(),
        "rule_type": "deprescribing",
        "structured_criterion_id": criterion_id,
        "headline": finding.headline or finding.medication or criterion_id,
        "finding_family": "deprescribing",
        "producer": "clinical_intelligence",
    }


def _merge_governed_deprescribing_findings(
    *,
    patient: dict[str, Any] | None,
    medications: list[dict[str, Any]] | None,
    risk_calculators: dict[str, Any] | None,
    enriched: list[Finding],
    report: dict[str, Any],
) -> tuple[list[Finding], dict[str, Any]]:
    """Attach active-snapshot deprescribing criteria (e.g. Beers) to the CI family output.

    The merge stage replaces all deprescribing-category findings with this family's
    output. Without this bridge, governed Beers criteria fire in the evaluator and
    are then dropped because the retired catalog path returns an empty list.
    """
    governed = [
        finding
        for finding in evaluate_governed_criteria(
            patient=patient,
            medications=medications or [],
            risk_calculators=risk_calculators,
        )
        if is_deprescribing_family_finding(finding)
        or finding.category == "deprescribing"
    ]
    if not governed:
        return enriched, report

    existing_ids = {
        str(finding.finding_id or (finding.extra or {}).get("structured_criterion_id") or "")
        for finding in enriched
        if finding.finding_id or (finding.extra or {}).get("structured_criterion_id")
    }
    report_findings = list(report.get("findings") or [])
    for finding in governed:
        criterion_id = str(
            finding.finding_id
            or (finding.extra or {}).get("structured_criterion_id")
            or ""
        )
        if criterion_id and criterion_id in existing_ids:
            continue
        extra = dict(finding.extra or {})
        extra["finding_family"] = "deprescribing"
        extra["producer"] = "clinical_intelligence"
        extra.setdefault("action", "deprescribe")
        finding.extra = extra
        finding.engine = "clinical_intelligence"
        finding.legacy_finding_type = finding.legacy_finding_type or "deprescribing"
        if not finding.headline:
            med_label = finding.medication or (
                finding.medications[0] if finding.medications else None
            )
            finding.headline = (
                f"{med_label} — Beers deprescribing review"
                if med_label
                else "Beers deprescribing review"
            )
        enriched.append(finding)
        if criterion_id:
            existing_ids.add(criterion_id)
        report_findings.append(_report_entry_from_governed_finding(finding))

    report = {
        **report,
        "findings": report_findings,
        "deprescribing_finding_count": len(report_findings),
        "overall_severity": _overall_severity(report_findings),
        "metadata": {
            **(report.get("metadata") or {}),
            "status": "active",
            "producer": "clinical_intelligence",
            "governed_deprescribing": True,
        },
    }
    return enriched, report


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
    return _merge_governed_deprescribing_findings(
        patient=patient,
        medications=medications,
        risk_calculators=risk_calculators,
        enriched=enriched,
        report=report,
    )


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

