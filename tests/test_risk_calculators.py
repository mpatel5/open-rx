"""Tests for ASCVD, CKD-EPI eGFR, and Cockcroft-Gault CrCl calculators."""

from backend.services.dosing.calculators import (
    calculate_ascvd_risk,
    calculate_ckd_epi_egfr,
    calculate_cockcroft_gault_crcl,
    enrich_patient_renal_labs,
    run_risk_calculators,
)


def test_ckd_epi_female():
    patient = {
        "age": 65,
        "sex": "female",
        "labs": {"creatinine": 1.2},
    }
    result = calculate_ckd_epi_egfr(patient)
    assert result["egfr_ml_min_1_73m2"] == 50.2


def test_cockcroft_gault_male():
    patient = {
        "age": 70,
        "sex": "male",
        "labs": {"creatinine": 1.5},
        "vitals": {"weight_kg": 80},
    }
    result = calculate_cockcroft_gault_crcl(patient)
    assert result["crcl_ml_min"] == 51.9


def test_enrich_fills_egfr_from_creatinine():
    patient = {
        "age": 65,
        "sex": "female",
        "labs": {"creatinine": 1.2},
        "vitals": {"weight_kg": 70},
    }
    enriched = enrich_patient_renal_labs(patient)
    assert enriched["labs"]["egfr"] == 50.2
    assert enriched["labs"]["crcl"] == 51.6


def test_ascvd_low_risk_male():
    patient = {
        "age": 55,
        "sex": "male",
        "smoking": False,
        "conditions": [],
        "vitals": {
            "total_cholesterol_mg_dl": 213,
            "hdl_mg_dl": 50,
            "systolic_bp_mmhg": 120,
            "bp_treated": False,
        },
    }
    result = calculate_ascvd_risk(patient, medications=[])
    assert result["ten_year_risk_percent"] == 5.4


def test_ascvd_missing_labs():
    patient = {"age": 55, "sex": "male"}
    result = calculate_ascvd_risk(patient, medications=[])
    assert result["ten_year_risk_percent"] is None
    assert "total cholesterol" in result["missing_inputs"]


def test_run_risk_calculators_bundle():
    patient = {
        "age": 70,
        "sex": "male",
        "conditions": ["Atrial fibrillation", "Hypertension"],
        "labs": {"creatinine": 1.5},
        "vitals": {"weight_kg": 80},
    }
    bundle = run_risk_calculators(patient, medications=[])
    assert bundle["cha2ds2_vasc"]["score"] >= 2
    assert bundle["ckd_epi_egfr"]["egfr_ml_min_1_73m2"] is not None
    assert bundle["cockcroft_gault_crcl"]["crcl_ml_min"] == 51.9
