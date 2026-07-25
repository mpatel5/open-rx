"""
Neutral regimen catalog rule evaluators shared by geriatric safety and deprescribing.

Condition matching, sedating PRN detection, anticholinergic burden, calculator gates,
and medication/class normalization live here — not inside family producers.
"""

from __future__ import annotations

from backend.services.clinical.allergy_detection import _get_ingredients, _normalize
from backend.services.normalization.matcher import (
    find_meds_for_rule,
    regimen_classes,
    regimen_has_rxclass,
)
from backend.services.normalization.sig_parser import get_med_sig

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


def conditions_blob(patient: dict) -> str:
    return " ".join(_normalize(item) for item in (patient.get("conditions") or []) if item)


def has_condition(keywords: list[str], patient: dict) -> bool:
    blob = conditions_blob(patient)
    return any(keyword in blob for keyword in keywords)


def med_ingredient_blob(med: dict) -> str:
    return " ".join(_normalize(i) for i in _get_ingredients(med))


def is_prn_med(med: dict) -> bool:
    sig = get_med_sig(med)
    combined = f"{sig.get('sig_text') or ''} {med.get('raw_name') or ''}".lower()
    return any(marker in combined for marker in PRN_MARKERS)


def count_anticholinergic_meds(medications: list[dict]) -> int:
    count = 0
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = med_ingredient_blob(med)
        classes = " ".join(_normalize(c) for c in regimen_classes([med]))
        if any(keyword in blob or keyword in classes for keyword in ANTICHOLINERGIC_KEYWORDS):
            count += 1
    return count


def count_opioid_meds(medications: list[dict]) -> int:
    count = 0
    for med in medications:
        if med.get("status") != "found":
            continue
        classes = regimen_classes([med])
        if any(any(k in _normalize(cls) for k in OPIOID_RXCLASS_KEYWORDS) for cls in classes):
            count += 1
            continue
        blob = med_ingredient_blob(med)
        if any(k in blob for k in ["morphine", "oxycodone", "hydrocodone", "fentanyl", "tramadol", "codeine"]):
            count += 1
    return count


def sedating_prn_meds(medications: list[dict]) -> list[str]:
    names: list[str] = []
    for med in medications:
        if med.get("status") != "found" or not is_prn_med(med):
            continue
        blob = med_ingredient_blob(med)
        classes = " ".join(_normalize(c) for c in regimen_classes([med]))
        if any(k in blob or k in classes for k in SEDATING_PRN_KEYWORDS):
            names.append(med.get("generic_name") or med.get("raw_name"))
        elif "benzodiazepine" in classes:
            names.append(med.get("generic_name") or med.get("raw_name"))
    return names


def has_sliding_scale_only_insulin(medications: list[dict]) -> bool:
    prn_short_acting = False
    has_basal = False
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = med_ingredient_blob(med)
        if "insulin" not in blob and not regimen_has_rxclass([med], ["insulin"]):
            continue
        if any(keyword in blob for keyword in BASAL_INSULIN_KEYWORDS):
            has_basal = True
        if any(keyword in blob for keyword in ["insulin regular", "insulin aspart", "insulin lispro", "regular insulin"]):
            if is_prn_med(med) or "correction" in (med.get("raw_name") or "").lower():
                prn_short_acting = True
    return prn_short_acting and not has_basal


def calculator_value(risk_calculators: dict | None, key: str):
    risk_calculators = risk_calculators or {}
    if key == "cha2ds2_vasc":
        return (risk_calculators.get("cha2ds2_vasc") or {}).get("score")
    return None


def calculator_gates_match(rule: dict, risk_calculators: dict | None) -> bool:
    gates = rule.get("requires_calculator") or {}
    if not gates:
        return True
    gte = gates.get("cha2ds2_vasc_gte")
    if gte is not None:
        score = calculator_value(risk_calculators, "cha2ds2_vasc")
        if score is None or score < gte:
            return False
    return True


def absent_ingredients(medications: list[dict], keywords: list[str]) -> bool:
    if not keywords:
        return True
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = med_ingredient_blob(med)
        if any(_normalize(keyword) in blob for keyword in keywords):
            return False
    return True


def patient_on_oral_anticoagulant(medications: list[dict]) -> bool:
    for med in medications:
        if med.get("status") != "found":
            continue
        blob = med_ingredient_blob(med)
        if any(keyword in blob for keyword in ORAL_ANTICOAGULANT_KEYWORDS):
            return True
        if regimen_has_rxclass([med], ["vitamin k antagonist", "direct factor xa inhibitor", "direct thrombin inhibitor"]):
            return True
    return False


def match_regimen_catalog_rule(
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
    if condition_keywords and not has_condition(condition_keywords, patient):
        return False, []

    if not calculator_gates_match(rule, risk_calculators):
        return False, []

    absent_classes = rule.get("absent_rxclass_keywords") or []
    if absent_classes and regimen_has_rxclass(medications, absent_classes):
        return False, []

    absent_ingredient_keywords = rule.get("absent_ingredient_keywords") or []
    if absent_ingredient_keywords and not absent_ingredients(medications, absent_ingredient_keywords):
        return False, []

    if rule.get("requires_multiple_opioids") and count_opioid_meds(medications) < 2:
        return False, []

    if rule.get("requires_duplicate_sedating_prn"):
        prns = sedating_prn_meds(medications)
        if len(prns) < 2:
            return False, []
        return True, prns

    if rule.get("requires_sliding_scale_only") and not has_sliding_scale_only_insulin(medications):
        return False, []

    burden_min = rule.get("requires_anticholinergic_burden_gte")
    if burden_min is not None and count_anticholinergic_meds(medications) < burden_min:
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
                or any(k in med_ingredient_blob(med) for k in ["morphine", "oxycodone", "hydrocodone", "fentanyl"])
            )
        ]
        return True, names

    if rule.get("requires_anticholinergic_burden_gte"):
        names = [
            med.get("generic_name") or med.get("raw_name")
            for med in medications
            if med.get("status") == "found"
            and any(k in med_ingredient_blob(med) for k in ANTICHOLINERGIC_KEYWORDS)
        ]
        return True, names

    if absent_classes or absent_ingredient_keywords:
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
