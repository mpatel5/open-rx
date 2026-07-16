"""
OpenRx Module: Deprescribing & Guideline Report UX

DYNAMIC
-------
• Catalog entries and immediate-action refs from deprescribing and guideline reports
"""

from __future__ import annotations

from backend.services.reports.clinical_text import truncate_excerpt
from backend.services.reports.evidence_metadata import enrich_catalog_entry

DEPRESCRIBING_FINDING_TYPE = "deprescribing"
GUIDELINE_FINDING_TYPES = frozenset({
    "guideline_gap",
    "guideline_optimization",
})

ACTION_HEADLINES = {
    "deprescribe": "Deprescribing review",
    "review_continuation": "Review long-term use",
    "switch_therapy": "Switch therapy",
    "start_therapy": "Guideline-directed therapy gap",
}


def _priority_for_severity(severity: str) -> str:
    if severity == "high":
        return "high"
    if severity in {"moderate", "needs_review"}:
        return "moderate"
    return "low"


def _headline_for_deprescribing(finding: dict) -> str:
    action = (finding.get("action") or "deprescribe").lower()
    return ACTION_HEADLINES.get(action, "Deprescribing review")


def _headline_for_guideline(finding: dict) -> str:
    if finding.get("headline"):
        return str(finding["headline"])
    rule_id = (finding.get("rule_id") or "").lower()
    if rule_id == "hyperkalemia_raas_triple":
        return "Hyperkalemia triple threat"
    if rule_id == "af_anticoagulant_antiplatelet_nsaid_triple":
        return "Triple antithrombotic bleeding risk"
    if rule_id == "copd_bronchodilator_monotherapy_gap":
        return "COPD LABA/LAMA gap"
    guideline = finding.get("guideline")
    rule_type = finding.get("rule_type") or "guideline_optimization"
    if guideline:
        if rule_type == "guideline_gap":
            return f"{guideline} — therapy gap"
        return f"{guideline} — optimization"
    return "Guideline optimization finding"


def _finding_id(finding: dict) -> str:
    if finding.get("rule_id"):
        return str(finding["rule_id"]).upper()
    return "GUIDELINE_FINDING"


def _medication_label(finding: dict) -> str | None:
    meds = finding.get("matched_medications") or []
    if not meds:
        return None
    if len(meds) == 1:
        return meds[0]
    return ", ".join(meds[:3])


def _catalog_entry_from_finding(finding: dict, *, finding_type: str) -> dict:
    rule_id = finding.get("rule_id")
    finding_id = _finding_id(finding)
    severity = finding.get("severity", "moderate")
    recommendation = finding.get("recommendation") or finding.get("reason") or ""
    reference_url = finding.get("reference_url")
    if finding.get("evidence_metadata"):
        reference_url = reference_url or finding["evidence_metadata"].get("reference_url")

    headline = (
        _headline_for_deprescribing(finding)
        if finding_type == DEPRESCRIBING_FINDING_TYPE
        else _headline_for_guideline(finding)
    )

    references = []
    if reference_url:
        references.append({
            "type": "evidence",
            "url": reference_url,
            "source": finding.get("source"),
        })

    entry = {
        "finding_id": finding_id,
        "medication": _medication_label(finding),
        "display_name": _medication_label(finding) or headline,
        "finding_type": finding_type,
        "headline": headline,
        "clinical_reason": finding.get("reason") or finding.get("matched_condition") or "",
        "severity": severity,
        "priority": _priority_for_severity(severity),
        "recommendation": recommendation,
        "evidence": finding.get("evidence") or [],
        "evidence_sources": [finding.get("source")] if finding.get("source") else [],
        "references": references,
        "match_type": finding.get("match_type"),
        "rule_id": rule_id,
        "rule_type": finding.get("rule_type"),
        "reference_url": reference_url,
        "guideline": finding.get("guideline"),
        "document_id": finding.get("document_id"),
        "route_id": finding.get("route_id"),
        "matched_medications": finding.get("matched_medications") or [],
        "therapeutic_alternatives": finding.get("therapeutic_alternatives") or [],
        "action": finding.get("action"),
    }
    if finding.get("evidence_metadata"):
        entry["evidence_metadata"] = finding["evidence_metadata"]
    return enrich_catalog_entry(entry)


def catalog_entries_from_deprescribing_report(deprescribing_report: dict | None) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for finding in (deprescribing_report or {}).get("findings") or []:
        entry = _catalog_entry_from_finding(finding, finding_type=DEPRESCRIBING_FINDING_TYPE)
        catalog[entry["finding_id"]] = entry
    return catalog


def catalog_entries_from_guideline_report(guideline_report: dict | None) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for finding in (guideline_report or {}).get("findings") or []:
        if finding.get("rule_type") == "deprescribing":
            continue
        rule_type = finding.get("rule_type") or "guideline_optimization"
        finding_type = rule_type if rule_type in GUIDELINE_FINDING_TYPES else "guideline_optimization"
        entry = _catalog_entry_from_finding(finding, finding_type=finding_type)
        catalog[entry["finding_id"]] = entry
    return catalog


def merge_optimization_findings_catalog(
    base_catalog: dict[str, dict] | None,
    *,
    deprescribing_report: dict | None = None,
    guideline_report: dict | None = None,
) -> dict[str, dict]:
    merged = dict(base_catalog or {})
    merged.update(catalog_entries_from_deprescribing_report(deprescribing_report))
    merged.update(catalog_entries_from_guideline_report(guideline_report))
    return merged


def optimization_immediate_action_refs(findings_catalog: dict[str, dict]) -> list[str]:
    types = GUIDELINE_FINDING_TYPES | {DEPRESCRIBING_FINDING_TYPE}
    refs = [
        finding_id
        for finding_id, finding in findings_catalog.items()
        if finding.get("finding_type") in types
        and finding.get("priority") in {"high", "moderate"}
    ]
    refs.sort(
        key=lambda finding_id: (
            findings_catalog[finding_id].get("display_name") or "",
            finding_id,
        ),
    )
    return refs


def deprescribing_finding_count(deprescribing_report: dict | None) -> int:
    if not deprescribing_report:
        return 0
    return int(
        deprescribing_report.get("deprescribing_finding_count")
        or len(deprescribing_report.get("findings") or [])
    )


def geriatric_safety_finding_count(geriatric_safety_report: dict | None) -> int:
    if not geriatric_safety_report:
        return 0
    return int(
        geriatric_safety_report.get("geriatric_safety_finding_count")
        or len(geriatric_safety_report.get("findings") or [])
    )


def guideline_optimizer_finding_count(guideline_report: dict | None) -> int:
    if not guideline_report:
        return 0
    findings = [
        item
        for item in (guideline_report.get("findings") or [])
        if item.get("rule_type") != "deprescribing"
    ]
    return len(findings)


def _public_finding_entry(finding: dict) -> dict:
    recommendation = finding.get("recommendation") or ""
    pub = {
        "rule_id": finding.get("rule_id"),
        "rule_type": finding.get("rule_type"),
        "match_type": finding.get("match_type"),
        "action": finding.get("action"),
        "severity": finding.get("severity"),
        "source": finding.get("source"),
        "guideline": finding.get("guideline"),
        "reference_url": finding.get("reference_url"),
        "document_id": finding.get("document_id"),
        "route_id": finding.get("route_id"),
        "matched_medications": finding.get("matched_medications") or [],
        "reason_excerpt": truncate_excerpt(finding.get("reason") or "") or None,
        "recommendation_excerpt": truncate_excerpt(recommendation) if recommendation else None,
    }
    if finding.get("therapeutic_alternatives"):
        pub["therapeutic_alternatives"] = finding["therapeutic_alternatives"]
    if finding.get("evidence_metadata"):
        pub["evidence_metadata"] = finding["evidence_metadata"]
    return pub


def public_deprescribing_report(deprescribing_report: dict | None) -> dict:
    report = deprescribing_report or {}
    return {
        "deprescribing_finding_count": deprescribing_finding_count(report),
        "overall_severity": report.get("overall_severity", "none"),
        "findings": [_public_finding_entry(item) for item in report.get("findings") or []],
        "coverage_note": report.get("coverage_note"),
    }


def public_geriatric_safety_report(geriatric_safety_report: dict | None) -> dict:
    report = geriatric_safety_report or {}
    return {
        "geriatric_safety_finding_count": geriatric_safety_finding_count(report),
        "overall_severity": report.get("overall_severity", "none"),
        "eligible": report.get("eligible", False),
        "patient_age": report.get("patient_age"),
        "findings": [_public_finding_entry(item) for item in report.get("findings") or []],
        "coverage_note": report.get("coverage_note"),
    }
