"""Unit tests for the clinical calculation engine."""

import pytest

from backend.services.calculations import (
    CalculationError,
    compute,
    list_formulas,
    try_compute,
)
from backend.services.dosing.calculators import (
    calculate_ckd_epi_egfr,
    calculate_cockcroft_gault_crcl,
    enrich_patient_renal_labs,
)
from backend.services.dosing.lab import corrected_calcium


def test_registry_lists_expected_formulas():
    ids = {f["formula_id"] for f in list_formulas()}
    expected = {
        "ckd_epi_2021_egfr",
        "cockcroft_gault_crcl",
        "bsa_mosteller",
        "bmi",
        "absolute_egfr",
        "anion_gap",
        "corrected_sodium",
        "serum_osmolality",
        "anc",
        "child_pugh",
        "meld",
        "r_ratio",
        "corrected_calcium",
    }
    assert expected.issubset(ids)
    ckd = next(f for f in list_formulas() if f["formula_id"] == "ckd_epi_2021_egfr")
    assert any("kidney.org" in (c.get("url") or "") for c in ckd["citations"])
    assert any("NEJMoa2102953" in (c.get("url") or "") for c in ckd["citations"])


def test_ckd_epi_2021_female_reference():
    result = compute(
        "ckd_epi_2021_egfr",
        {"creatinine_mg_dl": 1.2, "age": 65, "sex": "female"},
    )
    assert result["ok"] is True
    assert result["value"] == 50.2
    assert result["unit"] == "mL/min/1.73 m²"
    assert result["extras"]["ckd_stage"] == "G3"
    assert result["citations"]


def test_ckd_epi_accepts_umol_l():
    # 1.2 mg/dL ≈ 106.08 µmol/L
    result = compute(
        "ckd_epi_2021_egfr",
        {"creatinine_umol_l": 1.2 * 88.4, "age": 65, "sex": "female"},
    )
    assert result["value"] == 50.2


def test_ckd_epi_missing_sex_and_zero_creatinine():
    missing = try_compute("ckd_epi_2021_egfr", {"creatinine_mg_dl": 1.0, "age": 50})
    assert missing["ok"] is False
    assert "sex" in missing["error"]["missing"]

    with pytest.raises(CalculationError) as exc:
        compute("ckd_epi_2021_egfr", {"creatinine_mg_dl": 0, "age": 50, "sex": "male"})
    assert "creatinine" in str(exc.value).lower() or "creatinine_mg_dl" in exc.value.invalid


def test_cockcroft_gault_male_reference():
    result = compute(
        "cockcroft_gault_crcl",
        {"creatinine_mg_dl": 1.5, "age": 70, "weight_kg": 80, "sex": "male"},
    )
    assert result["value"] == 51.9
    assert result["unit"] == "mL/min"


def test_bsa_mosteller_and_bmi():
    bsa = compute("bsa_mosteller", {"height_cm": 170, "weight_kg": 70})
    assert bsa["value"] == 1.82
    bmi = compute("bmi", {"height_cm": 170, "weight_kg": 70})
    assert bmi["value"] == 24.2


def test_absolute_egfr():
    result = compute("absolute_egfr", {"egfr_indexed": 50.2, "bsa_m2": 1.82})
    assert result["value"] == round(50.2 * 1.82 / 1.73, 1)
    assert result["unit"] == "mL/min"


def test_anion_gap_with_and_without_potassium():
    plain = compute(
        "anion_gap",
        {"sodium_meq_l": 140, "chloride_meq_l": 104, "bicarbonate_meq_l": 24},
    )
    assert plain["value"] == 12.0
    with_k = compute(
        "anion_gap",
        {
            "sodium_meq_l": 140,
            "potassium_meq_l": 4.0,
            "chloride_meq_l": 104,
            "bicarbonate_meq_l": 24,
        },
    )
    assert with_k["value"] == 16.0


def test_corrected_sodium_hyperglycemia():
    result = compute(
        "corrected_sodium",
        {"sodium_meq_l": 130, "glucose_mg_dl": 400},
    )
    # 130 + 1.6 * ((400-100)/100) = 134.8
    assert result["value"] == 134.8


def test_serum_osmolality():
    result = compute(
        "serum_osmolality",
        {"sodium_meq_l": 140, "glucose_mg_dl": 90, "bun_mg_dl": 14},
    )
    # 2*140 + 90/18 + 14/2.8 = 280 + 5 + 5 = 290
    assert result["value"] == 290.0


def test_anc():
    result = compute(
        "anc",
        {"wbc_10e3_per_ul": 5.0, "neutrophil_percent": 50, "band_percent": 5},
    )
    assert result["value"] == 2750.0
    assert result["unit"] == "cells/µL"
    assert result["extras"]["anc_10e3_per_ul"] == 2.75


def test_child_pugh_class_b():
    result = compute(
        "child_pugh",
        {
            "bilirubin_mg_dl": 2.5,
            "albumin_g_dl": 3.0,
            "inr": 1.8,
            "ascites_grade": "mild",
            "encephalopathy_grade": "none",
        },
    )
    assert result["value"] == 9
    assert result["extras"]["class"] == "B"
    assert any(c.get("pmid") == "4541913" for c in result["citations"])


def test_meld_and_meld_na():
    base = compute(
        "meld",
        {"bilirubin_mg_dl": 1.0, "inr": 1.0, "creatinine_mg_dl": 1.0},
    )
    assert base["value"] == 6
    assert base["extras"]["meld"] == 6

    with_na = compute(
        "meld",
        {
            "bilirubin_mg_dl": 4.0,
            "inr": 2.0,
            "creatinine_mg_dl": 2.5,
            "sodium_meq_l": 130,
        },
    )
    assert with_na["extras"]["meld"] >= 12
    assert "meld_na" in with_na["extras"]
    assert with_na["value"] == with_na["extras"]["meld_na"]


def test_r_ratio_patterns():
    hep = compute(
        "r_ratio",
        {"alt_u_l": 400, "alp_u_l": 120, "alt_uln_u_l": 40, "alp_uln_u_l": 120},
    )
    assert hep["value"] == 10.0
    assert hep["extras"]["pattern"] == "hepatocellular"

    chol = compute(
        "r_ratio",
        {"alt_u_l": 40, "alp_u_l": 360, "alt_uln_u_l": 40, "alp_uln_u_l": 120},
    )
    assert chol["value"] == pytest.approx(0.33, abs=0.01)
    assert chol["extras"]["pattern"] == "cholestatic"


def test_corrected_calcium_engine_and_lab_wrapper():
    result = compute(
        "corrected_calcium",
        {"calcium_mg_dl": 8.0, "albumin_g_dl": 2.0},
    )
    assert result["value"] == 9.6
    assert corrected_calcium(8.0, 2.0) == 9.6


def test_dosing_wrappers_delegate_to_engine():
    patient = {
        "age": 65,
        "sex": "female",
        "labs": {"creatinine": 1.2},
        "vitals": {"weight_kg": 70},
    }
    egfr = calculate_ckd_epi_egfr(patient)
    assert egfr["egfr_ml_min_1_73m2"] == 50.2
    assert egfr["formula_id"] == "ckd_epi_2021_egfr"
    assert any("kidney.org" in (c.get("url") or "") for c in egfr["citations"])

    crcl = calculate_cockcroft_gault_crcl(patient)
    assert crcl["crcl_ml_min"] == 51.6
    assert crcl["formula_id"] == "cockcroft_gault_crcl"

    enriched = enrich_patient_renal_labs(patient)
    assert enriched["labs"]["egfr"] == 50.2
    assert enriched["labs"]["egfr_source"] == "ckd_epi_2021"
    assert enriched["labs"]["crcl"] == 51.6


def test_unknown_formula():
    with pytest.raises(CalculationError):
        compute("not_a_real_formula", {})
