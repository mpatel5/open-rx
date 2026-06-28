"""
OpenRx Module: Issue Registry

Links module-level reports to canonical findings_catalog issue_ids.

DYNAMIC
-------
• Annotates contra, dose, and interaction reports with finding_ref at runtime
"""

from __future__ import annotations

from backend.services.reports.safety_issues import FINDING_TYPE_ALIASES, _normalize, _renal_issue_type


def build_issue_registry(medication_safety_report: dict | None) -> dict[tuple[str, str], str]:
    registry: dict[tuple[str, str], str] = {}
    for med in (medication_safety_report or {}).get("medications") or []:
        med_key = _normalize(med.get("medication") or "")
        for finding in med.get("findings") or []:
            issue_id = finding.get("issue_id")
            finding_type = finding.get("finding_type") or ""
            if not issue_id or not med_key:
                continue
            registry[(med_key, finding_type)] = issue_id
    return registry


def _resolve_issue_id(
    registry: dict[tuple[str, str], str],
    medication: str,
    finding_type: str,
) -> str | None:
    med_key = _normalize(medication or "")
    if not med_key:
        return None
    canonical = FINDING_TYPE_ALIASES.get(finding_type, finding_type)
    issue_id = registry.get((med_key, canonical))
    if issue_id:
        return issue_id
    for (key, ftype), iid in registry.items():
        if ftype == canonical and (key in med_key or med_key in key):
            return iid
    return None


def annotate_reports_with_issue_ids(
    medication_safety_report: dict | None,
    contraindication_report: dict | None,
    dose_adjustment_report: dict | None,
    interaction_report: dict | None = None,
) -> None:
    """Attach canonical issue_id references so module reports point to one finding."""
    registry = build_issue_registry(medication_safety_report)

    for entry in (contraindication_report or {}).get("contraindications") or []:
        condition = entry.get("matched_condition") or "contraindication"
        finding_type = FINDING_TYPE_ALIASES.get(condition, condition)
        issue_id = _resolve_issue_id(registry, entry.get("medication") or "", finding_type)
        if issue_id:
            entry["issue_id"] = issue_id
            entry["unified_finding_ref"] = issue_id

    renal_block = (dose_adjustment_report or {}).get("renal") or {}
    for adjustment in renal_block.get("adjustments") or []:
        medication = adjustment.get("medication") or adjustment.get("matched_ingredient") or ""
        finding_type = _renal_issue_type(adjustment)
        issue_id = _resolve_issue_id(registry, medication, finding_type)
        if issue_id:
            adjustment["issue_id"] = issue_id
            adjustment["unified_finding_ref"] = issue_id

    for entry in (interaction_report or {}).get("interactions") or []:
        for drug_key in ("drug1", "drug2"):
            issue_id = _resolve_issue_id(registry, entry.get(drug_key) or "", "interaction")
            if issue_id:
                entry["issue_id"] = issue_id
                entry["unified_finding_ref"] = issue_id
                break
