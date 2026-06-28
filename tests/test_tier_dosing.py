"""Tests for Tier 2–5 dose adjustment modules."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_tier_dosing.db")
_GUIDELINE_DB = os.path.join(tempfile.gettempdir(), "openrx_test_tier_guideline.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_GUIDELINE_OVERRIDE_DB"] = _GUIDELINE_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.pipeline.dosing import build_dose_adjustment_report
from backend.pipeline.dosing.lab import corrected_calcium, enrich_electrolyte_labs
from backend.pipeline.sig_parser import parse_medication_sig
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def test_corrected_calcium():
    assert corrected_calcium(8.0, 2.0) == 9.6


def test_hyperkalemia_ace_hold():
    seed_label_fixtures()
    patient = {"labs": {"potassium": 5.6}}
    meds = [_med("Lisinopril 20 mg daily", "lisinopril")]
    report = build_dose_adjustment_report(meds, patient)
    assert report["electrolyte"]["adjustment_count"] >= 1
    assert report["electrolyte"]["adjustments"][0]["action"] == "hold_or_reduce"


def test_inr_warfarin_high():
    seed_label_fixtures()
    patient = {"labs": {"inr": 4.5}, "conditions": []}
    meds = [_med("Warfarin 5 mg daily", "warfarin")]
    report = build_dose_adjustment_report(meds, patient)
    assert report["inr"]["adjustments"][0]["action"] == "hold_and_vitamin_k"


def test_gentamicin_renal():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "male", "labs": {"creatinine": 2.0}, "vitals": {"weight_kg": 70}}
    meds = [_med("Gentamicin IV", "gentamicin")]
    report = build_dose_adjustment_report(meds, patient)
    assert report["renal"]["adjustment_count"] >= 1


def test_pgx_clopidogrel():
    seed_label_fixtures()
    patient = {"pharmacogenomics": {"cyp2c19_poor_metabolizer": True}}
    meds = [_med("Clopidogrel 75 mg daily", "clopidogrel")]
    report = build_dose_adjustment_report(meds, patient)
    assert report["pharmacogenomics"]["adjustments"][0]["action"] == "switch_therapy"


def test_hf_uptitrate_carvedilol():
    seed_label_fixtures()
    sig = parse_medication_sig("Carvedilol 3.125 mg tablet", ["Take 1 tablet twice daily"])
    sig["strength_mg"] = 3.125
    sig["frequency"] = "BID"
    sig["estimated_daily_dose_mg"] = 6.25
    patient = {"conditions": ["Heart failure with reduced EF"]}
    meds = [_med("Carvedilol 3.125 mg BID", "carvedilol", sig)]
    report = build_dose_adjustment_report(meds, patient)
    assert report["indication_titration"]["adjustment_count"] >= 1
    assert report["indication_titration"]["adjustments"][0]["action"] == "uptitrate"


def test_tdm_phenytoin_high():
    seed_label_fixtures()
    patient = {"labs": {"phenytoin_level": 22.0}}
    meds = [_med("Phenytoin 300 mg daily", "phenytoin")]
    report = build_dose_adjustment_report(meds, patient)
    assert report["tdm"]["adjustments"][0]["level_classification"] == "above_range"


def test_enrich_corrected_calcium():
    patient = enrich_electrolyte_labs({"labs": {"calcium": 8.2, "albumin": 2.5}})
    assert patient["labs"]["corrected_calcium"] == 9.4
