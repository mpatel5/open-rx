"""
Unified dose adjustment report — single entry point for label rules + clinical overrides.
"""

from __future__ import annotations

from backend.services.dosing.lab import enrich_electrolyte_labs
from backend.services.dosing.label_engine import (
    PEDIATRIC_AGE_MAX,
    TDM_LAB_KEYS,
    _estimate_hepatic_severity,
    evaluate_label_dose_rules,
)
from backend.services.dosing.override_engine import (
    build_family_override_report,
    evaluate_guideline_overrides,
)
from backend.services.dosing.calculators import calculate_ascvd_risk, enrich_patient_renal_labs

SEVERITY_RANK = {"none": 0, "low": 1, "moderate": 2, "high": 3}


def _max_severity(*values: str) -> str:
    best = "none"
    for value in values:
        if SEVERITY_RANK.get(value, 0) > SEVERITY_RANK.get(best, 0):
            best = value
    return best


def build_dose_adjustment_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    ascvd_result: dict | None = None,
) -> dict:
    from backend.dose_rule_db import ensure_rules_for_medications

    ensure_rules_for_medications(medications)
    patient = enrich_patient_renal_labs(patient or {})
    ascvd = ascvd_result if ascvd_result is not None else calculate_ascvd_risk(patient, medications)

    label_sourced = evaluate_label_dose_rules(
        medications, patient, skip_rules_ensure=True, skip_patient_enrich=True,
    )
    patient_electrolyte = enrich_electrolyte_labs(patient)
    override_report = evaluate_guideline_overrides(
        medications,
        patient_electrolyte,
        skip_rules_ensure=True,
        ascvd_result=ascvd,
    )

    overrides = {
        "electrolyte": build_electrolyte_dose_report(
            medications, patient_electrolyte, override_report=override_report, skip_enrich=True,
        ),
        "inr": build_inr_dose_report(medications, patient, override_report=override_report),
        "interaction": build_interaction_dose_report(medications, override_report=override_report),
        "geriatric": build_geriatric_dose_report(medications, patient, override_report=override_report),
        "statin": build_statin_dose_report(
            medications, patient, override_report=override_report, ascvd_result=ascvd,
        ),
        "weight_based": build_weight_dose_report(medications, patient, override_report=override_report),
        "pharmacogenomics": build_pharmacogenomics_dose_report(
            medications, patient, override_report=override_report,
        ),
        "indication_titration": build_indication_dose_report(
            medications, patient, override_report=override_report,
        ),
    }
    total_count = label_sourced["adjustment_count"] + sum(
        block.get("adjustment_count", 0) for block in overrides.values()
    )
    overall = _max_severity(
        label_sourced["overall_severity"],
        *(block.get("overall_severity", "none") for block in overrides.values()),
    )
    renal = build_renal_dose_report(medications, patient, label_report=label_sourced)
    return {
        "overall_severity": overall,
        "total_adjustment_count": total_count,
        "label_sourced": {
            "overall_severity": label_sourced["overall_severity"],
            "adjustment_count": label_sourced["adjustment_count"],
            "catalog": label_sourced["catalog"],
            "note": label_sourced["note"],
            "by_family": label_sourced["by_family"],
        },
        "overrides": overrides,
        "renal": renal,
        "tdm": build_tdm_dose_report(medications, patient, label_report=label_sourced),
        "hepatic": build_hepatic_dose_report(medications, patient, label_report=label_sourced),
        "pediatric": build_pediatric_dose_report(medications, patient, label_report=label_sourced),
        "antibiotic_insulin": build_antibiotic_insulin_dose_report(
            medications, patient, label_report=label_sourced,
        ),
        "electrolyte": overrides["electrolyte"],
        "inr": overrides["inr"],
        "interaction": overrides["interaction"],
        "geriatric": overrides["geriatric"],
        "statin": overrides["statin"],
        "weight_based": overrides["weight_based"],
        "pharmacogenomics": overrides["pharmacogenomics"],
        "indication_titration": overrides["indication_titration"],
        "coverage_note": (
            "Dose rules from FDA DailyMed SPL (openrx_dose_rules.db). "
            "PGx overrides from CPIC API sync (cpic_pharmacogenomics.json)."
        ),
    }


# --- Label-sourced family reports ---

def build_renal_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    label_report: dict | None = None,
) -> dict:
    report = dict((label_report or evaluate_label_dose_rules(medications, patient))["renal"])
    renal = report.get("renal_function") or {}
    if (
        report["adjustment_count"] == 0
        and renal.get("egfr") is None
        and renal.get("crcl") is None
        and not (patient or {}).get("on_dialysis")
    ):
        report["note"] = (
            "Renal dose guidance requires eGFR and/or creatinine with age, sex, and weight."
        )
    report["coverage_note"] = "Renal rules parsed from FDA DailyMed SPL labels."
    return report


def build_tdm_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    label_report: dict | None = None,
) -> dict:
    report = dict((label_report or evaluate_label_dose_rules(medications, patient))["tdm"])
    labs = (patient or {}).get("labs") or {}
    report["tdm_labs"] = {k: labs[k] for k in TDM_LAB_KEYS if labs.get(k) is not None}
    if report["adjustment_count"] == 0 and not report["tdm_labs"]:
        report["note"] = "TDM guidance requires measured levels and matching medication on the list."
    return report


def build_hepatic_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    label_report: dict | None = None,
) -> dict:
    report = dict((label_report or evaluate_label_dose_rules(medications, patient))["hepatic"])
    severity, lab_summary = _estimate_hepatic_severity(patient or {})
    if severity is None:
        report.setdefault("note", "Add bilirubin, albumin, and/or INR for hepatic dose guidance.")
    report["hepatic_severity"] = severity
    report["lab_summary"] = lab_summary
    return report


def build_pediatric_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    label_report: dict | None = None,
) -> dict:
    patient = patient or {}
    report = dict((label_report or evaluate_label_dose_rules(medications, patient))["pediatric"])
    report["age"] = patient.get("age")
    report["weight_kg"] = (patient.get("vitals") or {}).get("weight_kg")
    if not (patient.get("age") is not None and patient["age"] <= PEDIATRIC_AGE_MAX):
        report["note"] = f"Pediatric mg/kg dosing applies when age ≤{PEDIATRIC_AGE_MAX} years."
    elif report["weight_kg"] is None:
        report["note"] = "Add weight (kg) to calculate pediatric mg/kg dosing from the label."
    return report


def build_antibiotic_insulin_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    label_report: dict | None = None,
) -> dict:
    report = dict((label_report or evaluate_label_dose_rules(medications, patient))["antibiotic_insulin"])
    if report["adjustment_count"] == 0:
        report["note"] = "Requires antibiotics/insulin on list and documented eGFR/CrCl."
    return report


# --- Override family reports ---

def build_electrolyte_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
    skip_enrich: bool = False,
) -> dict:
    if not skip_enrich:
        patient = enrich_electrolyte_labs(patient or {})
    else:
        patient = patient or {}
    report = build_family_override_report(
        "electrolyte", medications, patient, override_report=override_report,
    )
    labs = patient.get("labs") or {}
    report["electrolytes"] = {
        k: labs[k]
        for k in ["potassium", "calcium", "corrected_calcium", "magnesium", "phosphorus", "sodium", "calcium_for_rules"]
        if labs.get(k) is not None
    }
    return report


def build_inr_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
) -> dict:
    patient = patient or {}
    report = build_family_override_report(
        "inr", medications, patient, override_report=override_report,
    )
    report["inr"] = (patient.get("labs") or {}).get("inr")
    if report["adjustments"]:
        report["inr_target"] = report["adjustments"][0].get("inr_target")
    return report


def build_interaction_dose_report(
    medications: list[dict],
    *,
    override_report: dict | None = None,
) -> dict:
    return build_family_override_report(
        "interaction", medications, {}, override_report=override_report,
    )


def build_geriatric_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
) -> dict:
    report = build_family_override_report(
        "geriatric", medications, patient or {}, override_report=override_report,
    )
    report["age"] = (patient or {}).get("age")
    return report


def build_pharmacogenomics_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
) -> dict:
    pgx = (patient or {}).get("pharmacogenomics") or {}
    report = build_family_override_report(
        "pharmacogenomics", medications, patient or {}, override_report=override_report,
    )
    report["pharmacogenomics"] = pgx
    report["active_phenotypes"] = [k for k, v in pgx.items() if v is True]
    return report


def build_statin_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
    ascvd_result: dict | None = None,
) -> dict:
    ascvd = ascvd_result if ascvd_result is not None else calculate_ascvd_risk(patient or {}, medications)
    report = build_family_override_report(
        "statin", medications, patient or {}, override_report=override_report,
    )
    report["ascvd_ten_year_risk_percent"] = ascvd.get("ten_year_risk_percent") if ascvd else None
    return report


def build_weight_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
) -> dict:
    report = build_family_override_report(
        "weight_based", medications, patient or {}, override_report=override_report,
    )
    report["weight_kg"] = ((patient or {}).get("vitals") or {}).get("weight_kg")
    return report


def build_indication_dose_report(
    medications: list[dict],
    patient: dict | None = None,
    *,
    override_report: dict | None = None,
) -> dict:
    patient = patient or {}
    report = build_family_override_report(
        "indication_titration", medications, patient, override_report=override_report,
    )
    conditions = " ".join(patient.get("conditions") or []).lower()
    report["conditions_evaluated"] = {
        "heart_failure": any(k in conditions for k in ["heart failure", "hfref", "chf"]),
        "atrial_fibrillation": any(k in conditions for k in ["atrial fibrillation", "afib", "a-fib"]),
    }
    return report
