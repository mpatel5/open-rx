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
from backend.services.findings.emitter import emit_catalog_rule_finding
from backend.services.normalization.matcher import (
    find_meds_for_rule,
    regimen_classes,
    regimen_has_rxclass,
)
from backend.services.normalization.sig_parser import get_med_sig
from backend.services.clinical.allergy_detection import _get_ingredients, _normalize

ANTICHOLINERGIC_KEYWORDS = [
    "diphenhydramine",
    "hydroxyzine",
    "promethazine",
    "oxybutynin",
    "tolterodine",
    "solifenacin",
    "darifenacin",
    "fesoterodine",
    "trospium",
    "benztropine",
    "trihexyphenidyl",
    "amitriptyline",
    "nortriptyline",
    "paroxetine",
]

OPIOID_RXCLASS_KEYWORDS = ["opioid", "opiate", "narcotic analgesic"]

ORAL_ANTICOAGULANT_KEYWORDS = [
    "warfarin",
    "apixaban",
    "rivaroxaban",
    "dabigatran",
    "edoxaban",
]

SEDATING_PRN_KEYWORDS = [
    "zolpidem",
    "zaleplon",
    "eszopiclone",
    "diphenhydramine",
    "hydroxyzine",
    "promethazine",
    "trazodone",
    "morphine",
    "oxycodone",
    "hydrocodone",
    "codeine",
    "alprazolam",
    "lorazepam",
    "diazepam",
    "clonazepam",
]

BASAL_INSULIN_KEYWORDS = [
    "insulin glargine",
    "insulin detemir",
    "insulin degludec",
    "insulin nph",
    "glargine",
    "detemir",
    "degludec",
    "nph insulin",
]

PRN_MARKERS = ("as needed", "prn", "when needed", "if needed")


def _conditions_blob(patient: dict) -> str:
    return " ".join(_normalize(item) for item in (patient.get("conditions") or []) if item)


def _has_condition(keywords: list[str], patient: dict) -> bool:
    blob = _conditions_blob(patient)
    return any(keyword in blob for keyword in keywords)


def _med_ingredient_blob(med: dict) -> str:
    return " ".join(_normalize(i) for i in _get_ingredients(med))


def _is_prn_med(med: dict) -> bool:
    sig = get_med_sig(med)
    combined = f"{sig.get('sig_text') or ''} {med.get('raw_name') or ''}".lower()
    return any(marker in combined for marker in PRN_MARKERS)


def _count_anticholinergic_meds(medications: list[dict]) -> int:
    count = 0
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = _med_ingredient_blob(med)
        classes = " ".join(_normalize(c) for c in regimen_classes([med]))
        if any(keyword in blob or keyword in classes for keyword in ANTICHOLINERGIC_KEYWORDS):
            count += 1
    return count


def _count_opioid_meds(medications: list[dict]) -> int:
    count = 0
    for med in medications:
        if med.get("status") != "found":
            continue
        classes = regimen_classes([med])
        if any(any(k in _normalize(cls) for k in OPIOID_RXCLASS_KEYWORDS) for cls in classes):
            count += 1
            continue
        blob = _med_ingredient_blob(med)
        if any(k in blob for k in ["morphine", "oxycodone", "hydrocodone", "fentanyl", "tramadol", "codeine"]):
            count += 1
    return count


def _sedating_prn_meds(medications: list[dict]) -> list[str]:
    names: list[str] = []
    for med in medications:
        if med.get("status") != "found" or not _is_prn_med(med):
            continue
        blob = _med_ingredient_blob(med)
        classes = " ".join(_normalize(c) for c in regimen_classes([med]))
        if any(k in blob or k in classes for k in SEDATING_PRN_KEYWORDS):
            names.append(med.get("generic_name") or med.get("raw_name"))
        elif "benzodiazepine" in classes:
            names.append(med.get("generic_name") or med.get("raw_name"))
    return names


def _has_sliding_scale_only_insulin(medications: list[dict]) -> bool:
    prn_short_acting = False
    has_basal = False
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = _med_ingredient_blob(med)
        if "insulin" not in blob and not regimen_has_rxclass([med], ["insulin"]):
            continue
        if any(keyword in blob for keyword in BASAL_INSULIN_KEYWORDS):
            has_basal = True
        if any(keyword in blob for keyword in ["insulin regular", "insulin aspart", "insulin lispro", "regular insulin"]):
            if _is_prn_med(med) or "correction" in (med.get("raw_name") or "").lower():
                prn_short_acting = True
    return prn_short_acting and not has_basal


def _calculator_value(risk_calculators: dict | None, key: str):
    risk_calculators = risk_calculators or {}
    if key == "cha2ds2_vasc":
        return (risk_calculators.get("cha2ds2_vasc") or {}).get("score")
    return None


def _calculator_gates_match(rule: dict, risk_calculators: dict | None) -> bool:
    gates = rule.get("requires_calculator") or {}
    if not gates:
        return True
    gte = gates.get("cha2ds2_vasc_gte")
    if gte is not None:
        score = _calculator_value(risk_calculators, "cha2ds2_vasc")
        if score is None or score < gte:
            return False
    return True


def _absent_ingredients(medications: list[dict], keywords: list[str]) -> bool:
    if not keywords:
        return True
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = _med_ingredient_blob(med)
        if any(_normalize(keyword) in blob for keyword in keywords):
            return False
    return True


def _patient_on_oral_anticoagulant(medications: list[dict]) -> bool:
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = _med_ingredient_blob(med)
        if any(keyword in blob for keyword in ORAL_ANTICOAGULANT_KEYWORDS):
            return True
        if regimen_has_rxclass([med], ["vitamin k antagonist", "direct factor xa inhibitor", "direct thrombin inhibitor"]):
            return True
    return False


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
    if not _has_condition(["atrial fibrillation", "afib", "a-fib"], patient):
        return False
    if not _patient_on_oral_anticoagulant(medications):
        return False
    score = _calculator_value(risk_calculators, "cha2ds2_vasc")
    return score is not None and score >= 2


def _rule_matches(
    rule: dict,
    medications: list[dict],
    patient: dict,
    *,
    risk_calculators: dict | None = None,
) -> tuple[bool, list[str]]:
    age = patient.get("age")
    min_age = rule.get("requires_age_gte")
    if min_age is not None:
        if age is None or age < min_age:
            return False, []

    condition_keywords = rule.get("requires_condition_keywords") or []
    if condition_keywords and not _has_condition(condition_keywords, patient):
        return False, []

    if not _calculator_gates_match(rule, risk_calculators):
        return False, []

    absent_classes = rule.get("absent_rxclass_keywords") or []
    if absent_classes and regimen_has_rxclass(medications, absent_classes):
        return False, []

    absent_ingredients = rule.get("absent_ingredient_keywords") or []
    if absent_ingredients and not _absent_ingredients(medications, absent_ingredients):
        return False, []

    if rule.get("requires_multiple_opioids") and _count_opioid_meds(medications) < 2:
        return False, []

    if rule.get("requires_duplicate_sedating_prn"):
        prns = _sedating_prn_meds(medications)
        if len(prns) < 2:
            return False, []
        return True, prns

    if rule.get("requires_sliding_scale_only") and not _has_sliding_scale_only_insulin(medications):
        return False, []

    burden_min = rule.get("requires_anticholinergic_burden_gte")
    if burden_min is not None and _count_anticholinergic_meds(medications) < burden_min:
        return False, []

    matched_meds = find_meds_for_rule(medications, rule)
    if rule.get("requires_sliding_scale_only") and matched_meds:
        return True, [med.get("generic_name") or med.get("raw_name") for med in matched_meds]

    if rule.get("requires_multiple_opioids"):
        names = [
            med.get("generic_name") or med.get("raw_name")
            for med in medications
            if med.get("status") == "found"
            and (
                any(any(k in _normalize(cls) for k in OPIOID_RXCLASS_KEYWORDS) for cls in regimen_classes([med]))
                or any(k in _med_ingredient_blob(med) for k in ["morphine", "oxycodone", "hydrocodone", "fentanyl"])
            )
        ]
        return True, names

    if rule.get("requires_anticholinergic_burden_gte"):
        names = [
            med.get("generic_name") or med.get("raw_name")
            for med in medications
            if med.get("status") == "found"
            and any(k in _med_ingredient_blob(med) for k in ANTICHOLINERGIC_KEYWORDS)
        ]
        return True, names

    if absent_classes or absent_ingredients:
        return True, ["current regimen"]

    if not matched_meds:
        return False, []

    duration_min = rule.get("requires_duration_days_gte")
    if duration_min is not None:
        long_term = [
            med.get("generic_name") or med.get("raw_name")
            for med in matched_meds
            if (med.get("therapy_duration_days") or 0) >= duration_min
        ]
        if not long_term:
            return False, []
        return True, long_term

    return True, [med.get("generic_name") or med.get("raw_name") for med in matched_meds]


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
