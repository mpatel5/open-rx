"""
OpenRx Module: Patient Labs

HARDCODED
----------
• Regimen-aware lab requirement heuristics (INR, potassium, renal, weight, TDM)
• CKD stage bands from engine_defaults CKD-EPI config

DYNAMIC
-------
• Documented labs and vitals from patient dict; computed eGFR/CrCl/corrected calcium
"""

from __future__ import annotations

from backend.engine_defaults import CALCULATORS, rxclass_keyword_group
from backend.services.dosing.calculators import enrich_patient_renal_labs
from backend.services.dosing.lab import enrich_electrolyte_labs
from backend.services.dosing.label_engine import TDM_LAB_KEYS
from backend.services.normalization.matcher import (
    find_meds_by_rxclass,
    meds_matching_classes,
    regimen_has_rxclass,
    regimen_ingredients,
)
from backend.services.clinical.allergy_detection import _normalize

DOCUMENTED_LAB_KEYS = (
    ("creatinine", "Creatinine"),
    ("egfr", "eGFR"),
    ("potassium", "Potassium"),
    ("inr", "INR"),
    ("calcium", "Calcium"),
    ("albumin", "Albumin"),
    ("magnesium", "Magnesium"),
    ("sodium", "Sodium"),
)

TDM_LAB_INGREDIENTS = {
    "digoxin_level": {"digoxin"},
    "vancomycin_trough": {"vancomycin"},
    "lithium_level": {"lithium"},
    "phenytoin_level": {"phenytoin"},
    "valproate_level": {"valproate", "valproic acid"},
    "carbamazepine_level": {"carbamazepine"},
    "theophylline_level": {"theophylline"},
}

TDM_LAB_LABELS = {
    "digoxin_level": "Digoxin level",
    "vancomycin_trough": "Vancomycin trough",
    "lithium_level": "Lithium level",
    "phenytoin_level": "Phenytoin level",
    "valproate_level": "Valproate level",
    "carbamazepine_level": "Carbamazepine level",
    "theophylline_level": "Theophylline level",
}

RENAL_DOSE_INGREDIENTS = {
    "metformin",
    "digoxin",
    "gabapentin",
    "pregabalin",
    "sulfamethoxazole",
    "trimethoprim",
    "apixaban",
    "rivaroxaban",
    "edoxaban",
    "dabigatran",
    "lithium",
    "allopurinol",
    "colchicine",
    "acyclovir",
    "famciclovir",
}

PEDIATRIC_AGE_MAX = 17


def apply_reproductive_sex_guards(patient: dict | None) -> dict:
    """Male patients cannot be pregnant or breastfeeding regardless of extraction noise."""
    patient = dict(patient or {})
    sex = str(patient.get("sex") or "").strip().lower()
    if sex in {"male", "man", "m"}:
        patient["pregnant"] = False
        patient["breastfeeding"] = False
        patient.pop("pregnancy_trimester", None)
    return patient


def enrich_patient_labs(patient: dict | None) -> dict:
    """Compute derived renal and electrolyte lab values once for the pipeline."""
    patient = apply_reproductive_sex_guards(patient)
    return enrich_electrolyte_labs(enrich_patient_renal_labs(patient))


def _lab_value(patient: dict, key: str):
    if key == "weight_kg":
        return (patient.get("vitals") or {}).get("weight_kg")
    return (patient.get("labs") or {}).get(key)


def _has_renal_lab(patient: dict) -> bool:
    return _lab_value(patient, "creatinine") is not None or _lab_value(patient, "egfr") is not None


def _ckd_stage(egfr: float) -> str | None:
    for band in CALCULATORS["ckd_epi_2021"]["ckd_stages"]:
        max_exclusive = band.get("max_exclusive")
        if max_exclusive is None or egfr < max_exclusive:
            return band["stage"]
    return None


def _conditions_blob(patient: dict) -> str:
    return " ".join(_normalize(item) for item in patient.get("conditions") or [])


def _has_ckd_context(patient: dict) -> bool:
    blob = _conditions_blob(patient)
    return any(
        token in blob
        for token in ("kidney", "renal", "ckd", "nephropathy", "dialysis", "anuria")
    )


def _needs_renal_labs(medications: list[dict], patient: dict) -> bool:
    if _has_ckd_context(patient):
        return True
    ingredients = regimen_ingredients(medications)
    if ingredients.intersection(RENAL_DOSE_INGREDIENTS):
        return True
    age = patient.get("age")
    if age is not None and age >= 65:
        if regimen_has_rxclass(medications, rxclass_keyword_group("ascvd_antihypertensive")):
            return True
    return False


def _append_missing(
    missing: list[dict],
    *,
    lab: str,
    label: str,
    reason: str,
    related_medications: list[str] | None = None,
) -> None:
    if any(item.get("lab") == lab for item in missing):
        return
    entry = {"lab": lab, "label": label, "reason": reason}
    if related_medications:
        entry["related_medications"] = related_medications
    missing.append(entry)


def assess_lab_gaps(medications: list[dict], patient: dict | None) -> dict:
    """Summarize documented labs and regimen-aware gaps for clinician reporting."""
    patient = enrich_patient_labs(patient or {})
    labs = patient.get("labs") or {}
    vitals = patient.get("vitals") or {}

    documented = []
    for key, label in DOCUMENTED_LAB_KEYS:
        value = labs.get(key)
        if value is None:
            continue
        if isinstance(value, float) and value == int(value):
            value = int(value)
        documented.append({
            "lab": key,
            "label": label,
            "value": value,
            "display": f"{label} {value}",
        })

    weight_kg = vitals.get("weight_kg")
    if weight_kg is not None:
        documented.append({
            "lab": "weight_kg",
            "label": "Weight",
            "value": weight_kg,
            "display": f"Weight {weight_kg} kg",
        })

    computed = []
    if labs.get("crcl") is not None:
        computed.append({
            "lab": "crcl",
            "label": "CrCl",
            "value": labs["crcl"],
            "source": "cockcroft_gault",
            "display": f"CrCl {labs['crcl']} mL/min",
        })
    if labs.get("egfr") is not None and labs.get("egfr_source") == "ckd_epi_2021":
        computed.append({
            "lab": "egfr",
            "label": "eGFR",
            "value": labs["egfr"],
            "source": "ckd_epi_2021",
            "display": f"eGFR {labs['egfr']} mL/min/1.73m² (calculated)",
        })
    if labs.get("corrected_calcium") is not None:
        computed.append({
            "lab": "corrected_calcium",
            "label": "Corrected calcium",
            "value": labs["corrected_calcium"],
            "source": labs.get("corrected_calcium_source") or "payne_formula",
            "display": f"Corrected calcium {labs['corrected_calcium']} mg/dL",
        })

    missing: list[dict] = []
    ingredients = regimen_ingredients(medications)

    if find_meds_by_rxclass(medications, ["vitamin k antagonist"]) and _lab_value(patient, "inr") is None:
        _append_missing(
            missing,
            lab="inr",
            label="INR",
            reason="Document INR for anticoagulant monitoring and warfarin dose guidance.",
            related_medications=meds_matching_classes(medications, ["vitamin k antagonist"]),
        )

    potassium_sensitive = (
        regimen_has_rxclass(medications, rxclass_keyword_group("ascvd_antihypertensive"))
        or find_meds_by_rxclass(medications, ["potassium-sparing diuretic", "aldosterone antagonist"])
        or {"lisinopril", "losartan", "valsartan", "spironolactone", "eplerenone", "amiloride"}
        .intersection(ingredients)
    )
    if potassium_sensitive and _lab_value(patient, "potassium") is None:
        _append_missing(
            missing,
            lab="potassium",
            label="Potassium",
            reason="Monitor potassium with ACE inhibitor, ARB, diuretic, or potassium-sparing therapy.",
            related_medications=sorted(
                meds_matching_classes(medications, rxclass_keyword_group("ascvd_antihypertensive"))
                + [
                    med.get("generic_name") or med.get("raw_name")
                    for med in find_meds_by_rxclass(
                        medications,
                        ["potassium-sparing diuretic", "aldosterone antagonist"],
                    )
                ]
            )[:6],
        )

    if _needs_renal_labs(medications, patient) and not _has_renal_lab(patient):
        _append_missing(
            missing,
            lab="creatinine",
            label="Creatinine or eGFR",
            reason="Renal function is required for dose adjustment, contraindication, and CKD staging.",
            related_medications=sorted(
                name
                for ingredient in ingredients.intersection(RENAL_DOSE_INGREDIENTS)
                for name in [ingredient]
            )[:6],
        )

    age = patient.get("age")
    if age is not None and age <= PEDIATRIC_AGE_MAX and weight_kg is None:
        _append_missing(
            missing,
            lab="weight_kg",
            label="Weight",
            reason="Weight (kg) is required for pediatric mg/kg dosing.",
        )

    for lab_key in TDM_LAB_KEYS:
        related_ingredients = TDM_LAB_INGREDIENTS.get(lab_key, set())
        if not ingredients.intersection(related_ingredients):
            continue
        if labs.get(lab_key) is not None:
            continue
        _append_missing(
            missing,
            lab=lab_key,
            label=TDM_LAB_LABELS.get(lab_key, lab_key.replace("_", " ").title()),
            reason="Therapeutic drug monitoring level is documented on the label for this medication.",
            related_medications=sorted(related_ingredients.intersection(ingredients)),
        )

    egfr = labs.get("egfr")
    renal_function = {
        "creatinine": labs.get("creatinine"),
        "egfr": egfr,
        "crcl": labs.get("crcl"),
        "ckd_stage": _ckd_stage(float(egfr)) if egfr is not None else None,
        "egfr_source": labs.get("egfr_source"),
    }

    return {
        "documented_labs": documented,
        "computed_labs": computed,
        "missing_labs": missing,
        "renal_function": renal_function,
        "labs_complete_for_regimen": not missing,
    }
