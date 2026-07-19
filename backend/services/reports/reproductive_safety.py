"""
OpenRx Module: Pregnancy & Lactation Report UX

DYNAMIC
-------
• Catalog entries and immediate-action refs from lactation/pregnancy safety reports
"""

from __future__ import annotations

import re

from backend.services.reports.clinical_text import truncate_excerpt
from backend.services.reports.evidence_metadata import enrich_catalog_entry

REPRODUCTIVE_FINDING_TYPES = frozenset({
    "lactation_safety",
    "pregnancy_safety",
})

MATCH_TYPE_CONTEXT = {
    "lactmed_record": "lactation",
    "mothertobaby_record": None,
    "guideline_rag": None,
    "lactation_rule": "lactation",
    "label_lactation": "lactation",
    "pregnancy_dose_rule": "pregnancy",
}


def _normalize_token(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def _priority_for_severity(severity: str) -> str:
    if severity == "high":
        return "high"
    if severity in {"moderate", "needs_review"}:
        return "moderate"
    return "low"


def _context_for_finding(finding: dict, *, default: str) -> str:
    match_type = finding.get("match_type") or ""
    if match_type in {"mothertobaby_record", "guideline_rag"}:
        condition = finding.get("matched_condition") or default
        if condition == "breastfeeding":
            return "lactation"
        if condition == "pregnancy":
            return "pregnancy"
        # RAG pregnancy engine findings default to pregnancy when condition absent.
        if match_type == "guideline_rag" and finding.get("category") == "pregnancy":
            return "pregnancy"
        if match_type == "guideline_rag" and finding.get("category") == "lactation":
            return "lactation"
    mapped = MATCH_TYPE_CONTEXT.get(match_type)
    if mapped:
        return mapped
    condition = finding.get("matched_condition") or ""
    if condition == "breastfeeding":
        return "lactation"
    if condition.startswith("pregnancy") or condition in {
        "first_trimester",
        "second_trimester",
        "third_trimester",
    }:
        return "pregnancy"
    return default


def _headline_for_finding(finding: dict, *, context: str) -> str:
    match_type = finding.get("match_type") or ""
    if match_type == "lactmed_record":
        return "Breastfeeding safety (LactMed)"
    if match_type == "medlineplus_pregnancy":
        return "Pregnancy safety (MedlinePlus)"
    if match_type == "dailymed_pregnancy":
        return "Pregnancy safety (DailyMed)"
    if match_type in {"mothertobaby_record", "guideline_rag"}:
        source = str(finding.get("source") or "")
        if "dailymed" in source.lower():
            label = "DailyMed"
        elif "mothertobaby" in source.lower() or match_type == "mothertobaby_record":
            label = "MotherToBaby"
        else:
            label = "evidence"
        if context == "lactation":
            return f"Breastfeeding safety ({label})"
        return f"Pregnancy safety ({label})"
    if match_type == "lactation_rule":
        return "Breastfeeding caution"
    if match_type == "label_lactation":
        return "Breastfeeding label warning"
    if match_type == "pregnancy_dose_rule":
        return "Pregnancy dosing adjustment"
    if context == "lactation":
        return "Breastfeeding safety review"
    return "Pregnancy safety review"


def _finding_id(finding: dict, *, context: str) -> str:
    if finding.get("rule_id"):
        return str(finding["rule_id"]).upper()
    medication = _normalize_token(finding.get("medication"))
    match_type = _normalize_token(finding.get("match_type") or context)
    return f"{context.upper()}_{medication}_{match_type}".upper()


def _catalog_entry_from_finding(finding: dict, *, context: str) -> dict:
    medication = finding.get("medication")
    severity = finding.get("severity", "moderate")
    recommendation = (
        finding.get("recommendation")
        or finding.get("summary_excerpt")
        or finding.get("label_excerpt")
        or ""
    )
    finding_id = _finding_id(finding, context=context)
    references = []
    reference_url = finding.get("reference_url")
    if reference_url:
        references.append({
            "type": "evidence",
            "url": reference_url,
            "source": finding.get("source"),
        })
    lactmed = finding.get("lactmed") or {}
    if lactmed.get("database_url"):
        references.append({
            "type": "database",
            "url": lactmed["database_url"],
            "source": "LactMed",
        })
    mothertobaby = finding.get("mothertobaby") or {}
    if mothertobaby.get("database_url"):
        references.append({
            "type": "database",
            "url": mothertobaby["database_url"],
            "source": "MotherToBaby",
        })

    entry = {
        "finding_id": finding_id,
        "medication": medication,
        "display_name": finding.get("raw_name") or medication,
        "finding_type": "lactation_safety" if context == "lactation" else "pregnancy_safety",
        "headline": _headline_for_finding(finding, context=context),
        "clinical_reason": finding.get("matched_condition") or context,
        "severity": severity,
        "priority": _priority_for_severity(severity),
        "recommendation": recommendation,
        "evidence": finding.get("evidence") or [],
        "evidence_sources": [finding.get("source")] if finding.get("source") else [],
        "references": references,
        "match_type": finding.get("match_type"),
        "reference_url": reference_url,
        "therapeutic_alternatives": finding.get("therapeutic_alternatives") or [],
        "reproductive_context": context,
    }
    if finding.get("evidence_metadata"):
        entry["evidence_metadata"] = finding["evidence_metadata"]
    return enrich_catalog_entry(entry)


def catalog_entries_from_lactation_report(lactation_report: dict | None) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for finding in (lactation_report or {}).get("findings") or []:
        entry = _catalog_entry_from_finding(finding, context="lactation")
        catalog[entry["finding_id"]] = entry
    return catalog


def catalog_entries_from_pregnancy_report(pregnancy_report: dict | None) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for finding in (pregnancy_report or {}).get("findings") or []:
        context = _context_for_finding(finding, default="pregnancy")
        entry = _catalog_entry_from_finding(finding, context=context)
        catalog[entry["finding_id"]] = entry
    return catalog


def merge_reproductive_findings_catalog(
    base_catalog: dict[str, dict] | None,
    *,
    lactation_report: dict | None = None,
    pregnancy_report: dict | None = None,
) -> dict[str, dict]:
    merged = dict(base_catalog or {})
    merged.update(catalog_entries_from_lactation_report(lactation_report))
    merged.update(catalog_entries_from_pregnancy_report(pregnancy_report))
    return merged


def reproductive_immediate_action_refs(findings_catalog: dict[str, dict]) -> list[str]:
    refs = [
        finding_id
        for finding_id, finding in findings_catalog.items()
        if finding.get("finding_type") in REPRODUCTIVE_FINDING_TYPES
        and finding.get("priority") in {"high", "moderate"}
    ]
    refs.sort(
        key=lambda finding_id: (
            findings_catalog[finding_id].get("display_name") or "",
            finding_id,
        ),
    )
    return refs


def merge_immediate_action_refs(*ref_lists: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for refs in ref_lists:
        for ref in refs:
            if ref in seen:
                continue
            seen.add(ref)
            merged.append(ref)
    return merged


def lactation_safety_count(lactation_report: dict | None) -> int:
    if not lactation_report:
        return 0
    return int(lactation_report.get("lactation_finding_count") or len(lactation_report.get("findings") or []))


def pregnancy_safety_count(pregnancy_report: dict | None) -> int:
    if not pregnancy_report:
        return 0
    return int(
        pregnancy_report.get("pregnancy_dose_finding_count")
        or pregnancy_report.get("pregnancy_safety_count")
        or len(pregnancy_report.get("findings") or [])
    )


def _public_finding_entry(finding: dict) -> dict:
    recommendation = finding.get("recommendation") or ""
    pub = {
        "medication": finding.get("medication"),
        "raw_name": finding.get("raw_name"),
        "rxcui": finding.get("rxcui"),
        "matched_condition": finding.get("matched_condition"),
        "severity": finding.get("severity"),
        "source": finding.get("source"),
        "match_type": finding.get("match_type"),
        "rule_id": finding.get("rule_id"),
        "reference_url": finding.get("reference_url"),
        "recommendation_excerpt": truncate_excerpt(recommendation) if recommendation else None,
    }
    if finding.get("therapeutic_alternatives"):
        pub["therapeutic_alternatives"] = finding["therapeutic_alternatives"]
    lactmed = finding.get("lactmed")
    if lactmed:
        pub["lactmed"] = lactmed
    mothertobaby = finding.get("mothertobaby")
    if mothertobaby:
        pub["mothertobaby"] = mothertobaby
    if finding.get("dose_suggestions"):
        pub["dose_suggestions"] = finding["dose_suggestions"]
    return pub
