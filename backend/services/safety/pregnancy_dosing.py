"""
OpenRx Module: Pregnancy Dosing

CURATED
-------
• data/reference/contraindications/pregnancy_dose_rules.json
• Clinical override pregnancy_dose family in clinical_dose_overrides.json

DYNAMIC
-------
• Patient pregnancy flag, trimester, and medication list
"""

from __future__ import annotations

from backend.reference_db import load_pregnancy_dose_rules_catalog
from backend.services.evidence.mothertobaby import (
    ATTRIBUTION as MOTHERTOBABY_ATTRIBUTION,
    fetch_mothertobaby_record,
    lookup_mothertobaby_sheet,
)
from backend.services.findings.emitter import (
    emit_catalog_rule_finding,
    emit_finding,
    evidence_from_retrieved,
    finding_to_legacy_dict,
)
from backend.services.optimization.therapeutic_alternatives import (
    attach_therapeutic_alternatives_to_pregnancy_dose_findings,
)
from backend.services.safety.contraindications import _med_matches_curated_rule
from backend.services.safety.allergies import _normalize


FACT_SHEETS_INDEX = "https://mothertobaby.org/fact-sheets/"


def _mothertobaby_url_for_drug(drug_name: str | None) -> str | None:
    """Resolve a drug-specific MotherToBaby fact-sheet URL when available."""
    sheet = lookup_mothertobaby_sheet(drug_name or "")
    if sheet and sheet.get("url"):
        return str(sheet["url"])
    return None


def _rule_with_mothertobaby_evidence(rule: dict, drug_name: str | None) -> dict:
    """Prefer drug-specific MotherToBaby page over the generic exposures index."""
    enriched = dict(rule)
    sheet_url = _mothertobaby_url_for_drug(drug_name)
    if sheet_url:
        enriched["reference_url"] = sheet_url
        enriched["source"] = "MotherToBaby"
    elif not enriched.get("reference_url"):
        enriched["reference_url"] = FACT_SHEETS_INDEX
        enriched["source"] = enriched.get("source") or "MotherToBaby"
    return enriched


def _active_pregnancy_triggers(patient: dict | None, catalog: dict) -> set[str]:
    patient = patient or {}
    from backend.services.safety.contraindications import _pregnancy_applicable

    if not _pregnancy_applicable(patient):
        return set()

    triggers = {"pregnancy"}
    trimester = patient.get("pregnancy_trimester")
    if trimester == 1:
        triggers.add("first_trimester")
    elif trimester == 2:
        triggers.add("second_trimester")
    elif trimester == 3:
        triggers.add("third_trimester")
    return triggers


def _overall_severity(findings: list[dict]) -> str:
    if not findings:
        return "none"
    priority = {"high": 3, "moderate": 2, "low": 1}
    return max(findings, key=lambda item: priority.get(item.get("severity", "low"), 0)).get(
        "severity",
        "high",
    )


def _attach_catalog_dose_suggestions(finding: dict, rule: dict) -> None:
    suggestions = rule.get("dose_suggestions") or []
    if not suggestions:
        return
    finding["dose_suggestions"] = suggestions


def check_pregnancy_dosing(
    medications: list[dict],
    patient: dict | None = None,
) -> dict:
    patient = patient or {}
    catalog = load_pregnancy_dose_rules_catalog()
    active_triggers = _active_pregnancy_triggers(patient, catalog)

    if not active_triggers:
        return {
            "pregnancy_dose_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "patient_triggers_evaluated": [],
            "coverage_note": (
                "Pregnancy dosing checks apply when pregnancy is documented on the patient profile."
            ),
        }

    findings: list[dict] = []
    for med in medications:
        if med.get("status") != "found":
            continue
        drug_name = med.get("generic_name") or med.get("raw_name")
        for rule in catalog.get("rules") or []:
            trigger_id = rule.get("trigger_id")
            if trigger_id not in active_triggers:
                continue
            matched_value = _med_matches_curated_rule(med, rule)
            if not matched_value:
                continue
            sheet_url = _mothertobaby_url_for_drug(drug_name)
            evidence_rule = _rule_with_mothertobaby_evidence(rule, drug_name)
            source_label = "MotherToBaby" if sheet_url else "Pregnancy dosing catalog"
            finding = emit_catalog_rule_finding(
                category="pregnancy",
                rule=evidence_rule,
                catalog=catalog,
                engine="pregnancy_dosing",
                match_type="pregnancy_dose_rule",
                recommendation=rule.get("recommendation") or "",
                rationale=trigger_id,
                medication=drug_name,
                display_name=med.get("raw_name"),
                legacy_finding_type="pregnancy_safety",
                legacy_fields={
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "matched_condition": trigger_id,
                    "action": rule.get("action"),
                    "source": source_label,
                    "matched_value": matched_value,
                    "reference_url": evidence_rule.get("reference_url"),
                },
                extra={
                    "matched_condition": trigger_id,
                    "matched_value": matched_value,
                    "action": rule.get("action"),
                },
            )
            _attach_catalog_dose_suggestions(finding, rule)
            findings.append(finding)

        mothertobaby = fetch_mothertobaby_record(drug_name)
        if mothertobaby and mothertobaby.get("pregnancy_summary"):
            recommendation = (
                mothertobaby.get("pregnancy_excerpt")
                or mothertobaby.get("pregnancy_summary")
            )
            reference_url = mothertobaby.get("reference_url") or mothertobaby.get("database_url")
            mtb_finding = emit_finding(
                category="pregnancy",
                severity=mothertobaby.get("pregnancy_severity", "moderate"),
                recommendation=recommendation or "",
                rationale="pregnancy",
                evidence=evidence_from_retrieved(
                    source=MOTHERTOBABY_ATTRIBUTION,
                    reference_url=reference_url or "",
                    citation=recommendation,
                    last_updated=mothertobaby.get("last_modified"),
                ),
                confidence="high",
                medication=drug_name,
                display_name=med.get("raw_name"),
                rule_id=f"mothertobaby_{_normalize(drug_name)}",
                engine="pregnancy_dosing",
                match_type="mothertobaby_record",
                reference_url=reference_url,
                legacy_finding_type="pregnancy_safety",
                extra={
                    "matched_condition": "pregnancy",
                    "mothertobaby": {
                        "last_modified": mothertobaby.get("last_modified"),
                        "intro_excerpt": mothertobaby.get("intro_excerpt"),
                        "database_url": mothertobaby.get("database_url"),
                    },
                },
            )
            mtb_entry = finding_to_legacy_dict(
                mtb_finding,
                legacy_fields={
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "source": MOTHERTOBABY_ATTRIBUTION,
                },
            )
            findings.append(mtb_entry)

    attach_therapeutic_alternatives_to_pregnancy_dose_findings(
        findings,
        medications=medications,
        patient=patient,
    )

    return {
        "pregnancy_dose_finding_count": len(findings),
        "overall_severity": _overall_severity(findings),
        "findings": findings,
        "patient_triggers_evaluated": sorted(active_triggers),
        "pregnancy_trimester": patient.get("pregnancy_trimester"),
        "coverage_note": (
            "Pregnancy dose adjustments evaluated via MotherToBaby fact sheets, curated trimester-aware "
            "rules with structured dose suggestions, and therapeutic alternatives."
        ),
    }
