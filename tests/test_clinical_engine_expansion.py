"""Tests for expanded clinical engine: weight/BSA, pregnancy, lactation, Child-Pugh, deprescribing."""

import os
import tempfile

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_clinical_engine.db")
_DOSE_DB = os.path.join(tempfile.gettempdir(), "openrx_test_clinical_engine_dose.db")
os.environ["OPENRX_REFERENCES_DB"] = _REF_DB
os.environ["OPENRX_DOSE_RULES_DB"] = _DOSE_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.reference_db import ensure_reference_db, seed_reference_db
from backend.services.dosing.adjustments import build_dose_adjustment_report
from backend.services.dosing.calculators import (
    calculate_bsa_mosteller,
    calculate_child_pugh,
    enrich_patient_bsa,
)
from backend.services.dosing.override_engine import evaluate_guideline_overrides
from backend.services.optimization.deprescribing import build_deprescribing_report
from backend.services.safety.lactation import check_lactation_safety
from backend.services.safety.pregnancy_dosing import check_pregnancy_dosing
from backend.services.normalization.sig_parser import parse_medication_sig
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def _setup():
    seed_reference_db(force=True)
    ensure_reference_db()
    seed_label_fixtures()


def test_bsa_mosteller_calculation():
    patient = {"vitals": {"height_cm": 170, "weight_kg": 70}}
    result = calculate_bsa_mosteller(patient)
    assert result["bsa_m2"] == 1.82
    enriched = enrich_patient_bsa(patient)
    assert enriched["vitals"]["bsa_m2"] == 1.82


def test_child_pugh_class_b():
    patient = {
        "conditions": ["decompensated cirrhosis"],
        "labs": {
            "bilirubin": 2.5,
            "albumin": 3.0,
            "inr": 1.8,
            "ascites_grade": "mild",
            "encephalopathy_grade": "none",
        },
    }
    result = calculate_child_pugh(patient)
    assert result["score"] == 9
    assert result["class"] == "B"


def test_apixaban_weight_based_reduction():
    _setup()
    patient = {
        "age": 82,
        "labs": {"creatinine": 1.6},
        "vitals": {"weight_kg": 55},
    }
    sig = parse_medication_sig(
        "Apixaban 5 mg tablet",
        ["Take 1 tablet by mouth twice daily"],
    )
    meds = [_med("Apixaban 5 mg tablet", "apixaban", sig)]
    report = evaluate_guideline_overrides(meds, patient)
    weight = report["weight_based"]
    assert weight["adjustment_count"] >= 1
    assert weight["adjustments"][0]["criteria_met"]


def test_zolpidem_geriatric_max_dose():
    _setup()
    patient = {"age": 72}
    sig = parse_medication_sig(
        "Zolpidem 10 mg tablet",
        ["Take 1 tablet by mouth at bedtime"],
    )
    meds = [_med("Zolpidem 10 mg tablet", "zolpidem", sig)]
    report = evaluate_guideline_overrides(meds, patient)
    geriatric = report["geriatric"]
    assert geriatric["adjustment_count"] >= 1
    assert geriatric["adjustments"][0]["dose_check"]["status"] == "exceeds_limit"


def test_acetaminophen_pediatric_mg_kg_cap():
    _setup()
    patient = {"age": 6, "vitals": {"weight_kg": 20}}
    sig = parse_medication_sig(
        "Acetaminophen 650 mg tablet",
        ["Take 1 tablet by mouth five times daily"],
    )
    sig["estimated_daily_dose_mg"] = 1600
    meds = [_med("Acetaminophen 650 mg tablet", "acetaminophen", sig)]
    report = evaluate_guideline_overrides(meds, patient)
    weight = report["weight_based"]
    assert weight["adjustment_count"] >= 1
    assert weight["adjustments"][0]["dose_check"]["status"] == "exceeds_limit"


def test_hepatic_child_pugh_override():
    _setup()
    patient = {
        "conditions": ["cirrhosis"],
        "labs": {
            "bilirubin": 2.5,
            "albumin": 3.0,
            "inr": 1.8,
            "ascites_grade": "mild",
            "encephalopathy_grade": "none",
        },
    }
    sig = parse_medication_sig(
        "Oxycodone 5 mg tablet",
        ["Take 1 tablet by mouth every 6 hours as needed"],
    )
    meds = [_med("Oxycodone 5 mg tablet", "oxycodone", sig)]
    report = evaluate_guideline_overrides(meds, patient)
    hepatic = report["hepatic"]
    assert hepatic["adjustment_count"] >= 1
    assert hepatic["adjustments"][0]["child_pugh_class"] == "B"


def test_pregnancy_dose_catalog_and_override():
    _setup()
    patient = {"pregnant": True, "pregnancy_trimester": 1}
    sig = parse_medication_sig(
        "Warfarin 5 mg tablet",
        ["Take 1 tablet by mouth daily"],
    )
    meds = [_med("Warfarin 5 mg tablet", "warfarin", sig)]
    catalog_report = check_pregnancy_dosing(meds, patient)
    assert catalog_report["pregnancy_dose_finding_count"] >= 1

    dose_report = build_dose_adjustment_report(meds, patient)
    pregnancy = dose_report["pregnancy_dose"]
    assert pregnancy["adjustment_count"] >= 1


def test_lactation_safety_lithium():
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg capsule", "lithium")]
    report = check_lactation_safety(meds, patient)
    assert report["lactation_finding_count"] >= 1
    assert report["overall_severity"] == "high"


def test_deprescribing_zolpidem_elderly():
    patient = {"age": 78}
    meds = [_med("Zolpidem 10 mg tablet", "zolpidem")]
    report = build_deprescribing_report(meds, patient)
    assert report["deprescribing_finding_count"] >= 1
    assert any(item["rule_id"] == "beers_zolpidem_elderly" for item in report["findings"])
