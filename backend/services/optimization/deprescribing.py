"""
OpenRx Module: Deprescribing Rules

CURATED
-------
• data/reference/deprescribing/deprescribing_rules.json

DYNAMIC
-------
• Patient age, conditions, calculators, medication list, therapy duration metadata
"""

from __future__ import annotations

from backend.reference_db import load_deprescribing_rules_catalog
from backend.services.clinical.regimen_rule_evaluators import (
    calculator_value,
    count_opioid_meds,
    has_condition,
    match_regimen_catalog_rule,
    med_ingredient_blob,
    patient_on_oral_anticoagulant,
    sedating_prn_meds,
)
from backend.services.findings.emitter import emit_catalog_rule_finding

_rule_matches = match_regimen_catalog_rule


def _skip_anticoagulant_beers_review(
    rule: dict,
    *,
    patient: dict,
    medications: list[dict],
    risk_calculators: dict | None,
) -> bool:
    """Do not flag stroke-prevention anticoagulation as deprescribing when still indicated."""
    if rule.get("rule_id") != "oral_anticoagulants__geriatric_patients":
        return False
    if not has_condition(["atrial fibrillation", "afib", "a-fib"], patient):
        return False
    if not patient_on_oral_anticoagulant(medications):
        return False
    score = calculator_value(risk_calculators, "cha2ds2_vasc")
    return score is not None and score >= 2


def evaluate_deprescribing_rules(
    medications: list[dict],
    patient: dict | None = None,
    *,
    risk_calculators: dict | None = None,
) -> list[dict]:
    patient = patient or {}
    catalog = load_deprescribing_rules_catalog()
    findings: list[dict] = []

    for rule in catalog.get("rules") or []:
        matched, med_names = _rule_matches(
            rule,
            medications,
            patient,
            risk_calculators=risk_calculators,
        )
        if not matched:
            continue
        if _skip_anticoagulant_beers_review(
            rule,
            patient=patient,
            medications=medications,
            risk_calculators=risk_calculators,
        ):
            continue
        finding = emit_catalog_rule_finding(
            category="deprescribing",
            rule=rule,
            catalog=catalog,
            engine="deprescribing",
            match_type="deprescribing_rule",
            recommendation=rule.get("recommendation") or "",
            rationale=rule.get("reason") or "",
            medications=med_names,
            legacy_fields={
                "rule_type": "deprescribing",
                "action": rule.get("action", "deprescribe"),
                "source": rule.get("source", "Deprescribing catalog"),
            },
            extra={"action": rule.get("action", "deprescribe"), "rule_type": "deprescribing"},
        )
        findings.append(finding)

    return findings


def build_deprescribing_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    risk_calculators: dict | None = None,
) -> dict:
    findings = evaluate_deprescribing_rules(
        medications,
        patient,
        risk_calculators=risk_calculators,
    )
    severities = [item.get("severity", "low") for item in findings]
    overall = "none"
    if "high" in severities:
        overall = "high"
    elif "moderate" in severities:
        overall = "moderate"
    elif findings:
        overall = "low"

    return {
        "deprescribing_finding_count": len(findings),
        "overall_severity": overall,
        "findings": findings,
        "coverage_note": (
            "Deprescribing rules use curated AGS Beers, STOPP, and START-inspired medication-list checks."
        ),
    }
