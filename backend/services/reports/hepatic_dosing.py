"""
OpenRx Module: Hepatic Dose Report UX
"""

from __future__ import annotations

from backend.services.reports.evidence_metadata import enrich_catalog_entry


def _hepatic_adjustments(dose_adjustment_report: dict | None) -> list[dict]:
    if not dose_adjustment_report:
        return []

    adjustments: list[dict] = []
    hepatic = dose_adjustment_report.get("hepatic") or {}
    for item in hepatic.get("adjustments") or []:
        adjustments.append({**item, "source_family": "label_hepatic"})

    override = dose_adjustment_report.get("hepatic_override") or {}
    for item in override.get("adjustments") or []:
        adjustments.append({**item, "source_family": "child_pugh_override"})

    return adjustments


def child_pugh_snapshot(dose_adjustment_report: dict | None) -> dict | None:
    if not dose_adjustment_report:
        return None
    for key in ("hepatic_override", "hepatic"):
        block = dose_adjustment_report.get(key) or {}
        if block.get("child_pugh"):
            return block["child_pugh"]
    return None


def hepatic_dose_count(dose_adjustment_report: dict | None) -> int:
    return len(_hepatic_adjustments(dose_adjustment_report))


def hepatic_dose_summary(dose_adjustment_report: dict | None) -> dict:
    adjustments = _hepatic_adjustments(dose_adjustment_report)
    child_pugh = child_pugh_snapshot(dose_adjustment_report)
    overall = "none"
    rank = {"none": 0, "low": 1, "moderate": 2, "high": 3}
    for item in adjustments:
        severity = item.get("severity", "moderate")
        if rank.get(severity, 0) > rank.get(overall, 0):
            overall = severity

    hepatic = dose_adjustment_report.get("hepatic") if dose_adjustment_report else {}
    override = dose_adjustment_report.get("hepatic_override") if dose_adjustment_report else {}
    return {
        "hepatic_dose_count": len(adjustments),
        "overall_severity": overall,
        "child_pugh": child_pugh,
        "hepatic_severity": hepatic.get("hepatic_severity"),
        "lab_summary": hepatic.get("lab_summary"),
        "adjustments": adjustments,
        "note": hepatic.get("note") or override.get("note"),
    }


def catalog_entries_from_hepatic_report(dose_adjustment_report: dict | None) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for item in _hepatic_adjustments(dose_adjustment_report):
        medication = item.get("medication") or item.get("matched_ingredient") or "medication"
        rule_id = item.get("rule_id") or f"hepatic_{medication}"
        finding_id = str(rule_id).upper()
        severity = item.get("severity", "moderate")
        catalog[finding_id] = enrich_catalog_entry({
            "finding_id": finding_id,
            "medication": medication,
            "display_name": item.get("raw_name") or medication,
            "finding_type": "hepatic_dose",
            "headline": "Hepatic dose adjustment",
            "clinical_reason": item.get("child_pugh_class") or item.get("hepatic_severity") or "hepatic impairment",
            "severity": severity,
            "priority": "high" if severity == "high" else "moderate",
            "recommendation": item.get("how_to_adjust") or item.get("recommendation") or item.get("action") or "",
            "evidence": [{
                "source": item.get("source") or item.get("guideline") or "Child-Pugh hepatic guidance",
                "type": item.get("source_family") or "hepatic_dose",
                "rule_id": item.get("rule_id"),
                "reference_url": item.get("reference_url"),
                "citation": item.get("how_to_adjust") or item.get("recommendation"),
                "evidence_level": "label" if item.get("reference_url") else "consensus",
            }] if item.get("how_to_adjust") or item.get("reference_url") else [],
            "evidence_sources": [item.get("guideline") or item.get("source") or "Child-Pugh hepatic guidance"],
            "references": [],
            "child_pugh_class": item.get("child_pugh_class"),
            "reference_url": item.get("reference_url"),
            "match_type": item.get("source_family") or "hepatic_dose",
            "rule_id": item.get("rule_id"),
        })
    return catalog


def hepatic_immediate_action_refs(findings_catalog: dict[str, dict]) -> list[str]:
    refs = [
        finding_id
        for finding_id, finding in findings_catalog.items()
        if finding.get("finding_type") == "hepatic_dose"
        and finding.get("priority") in {"high", "moderate"}
    ]
    refs.sort(
        key=lambda finding_id: (
            findings_catalog[finding_id].get("display_name") or "",
            finding_id,
        ),
    )
    return refs
