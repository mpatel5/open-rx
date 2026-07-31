"""
Lab-based medication rules — RxClass routing + FDA label excerpts.

Agent-specific renal/dose limits (e.g. metformin eGFR bands) are evaluated via
DailyMed SPL parsing in the label dose engine, not static thresholds here.
"""

from __future__ import annotations

from backend.services.clinical.allergy_detection import _get_ingredients, _normalize
from backend.services.normalization.matcher import find_meds_by_rxclass, regimen_has_all_rxclass_groups
from backend.services.normalization.matcher import find_meds_by_rxclass, regimen_has_rxclass


def load_lab_medication_rules() -> list[dict]:
    return []


def _lab_value(labs: dict, key: str):
    return labs.get(key)


def _compare(value: float, op: str, threshold: float) -> bool:
    if op == ">=":
        return value >= threshold
    if op == "<=":
        return value <= threshold
    if op == ">":
        return value > threshold
    if op == "<":
        return value < threshold
    return False


def _in_range(value: float, spec: dict) -> bool:
    minimum = spec.get("min")
    maximum = spec.get("max_exclusive")
    if minimum is not None and value < minimum:
        return False
    if maximum is not None and value >= maximum:
        return False
    return True


def check_lab_based_rules(medications: list[dict], patient: dict | None = None) -> list[dict]:
    patient = patient or {}
    labs = patient.get("labs") or {}
    findings = []

    for rule in load_lab_medication_rules():
        if not regimen_has_rxclass(medications, rule.get("rxclass_keywords") or []):
            continue

        lab_key = rule["lab_key"]
        value = _lab_value(labs, lab_key)
        if value is None:
            continue

        matched = False
        if rule.get("op_range"):
            matched = _in_range(float(value), rule["op_range"])
        elif rule.get("op"):
            matched = _compare(float(value), rule["op"], float(rule["value"]))

        if not matched:
            continue

        if rule.get("requires_egfr_above") is not None:
            egfr = labs.get("egfr")
            if egfr is None or egfr < rule["requires_egfr_above"]:
                continue

        matched_meds = find_meds_by_rxclass(medications, rule.get("rxclass_keywords") or [])
        med_names = sorted(
            {m.get("generic_name") or m.get("raw_name") for m in matched_meds if m.get("generic_name") or m.get("raw_name")}
        )

        findings.append({
            "rule_id": rule["rule_id"],
            "guideline": rule["guideline"],
            "rule_type": rule["rule_type"],
            "severity": rule["severity"],
            "lab_value": {lab_key: value, **({"egfr_source": labs.get("egfr_source")} if lab_key == "egfr" else {})},
            "matched_medications": med_names[:5],
            "matched_rxclass": rule.get("rxclass_keywords", [])[:3],
            "reason": rule["reason"],
            "recommendation": rule["recommendation"],
            "document_id": rule.get("document_id"),
            "reference_url": rule.get("reference_url"),
            "source": f"{rule['guideline']} (RxClass + FDA label reference)",
        })

    return findings


from backend.services.clinical.allergy_detection import _get_ingredients, _normalize  # noqa: E402,F401
