"""Tests for renal dose adjustment guidance (label-sourced)."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_renal_dosing.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.services.clinical.renal_dosing_detection import build_renal_dose_report
from backend.services.dosing import build_dose_adjustment_report
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def test_metformin_reduce_dose_band():
    seed_label_fixtures()
    patient = {
        "age": 70,
        "sex": "female",
        "labs": {"egfr": 40},
        "vitals": {"weight_kg": 70},
    }
    meds = [_med("Metformin 1000 mg tablet twice daily", "metformin")]
    report = build_renal_dose_report(meds, patient)
    assert report["adjustment_count"] == 1
    adj = report["adjustments"][0]
    assert adj["action"] == "reduce_dose"
    assert "1000 mg" in adj["max_recommended_dose"]
    assert adj["how_to_adjust"]
    assert adj["dose_check"]["status"] == "exceeds_limit"


def test_metformin_contraindicated():
    seed_label_fixtures()
    patient = {"age": 75, "sex": "male", "labs": {"egfr": 25}}
    meds = [_med("Metformin 500 mg daily", "metformin")]
    report = build_renal_dose_report(meds, patient)
    assert report["adjustments"][0]["action"] == "contraindicated"
    assert report["overall_severity"] == "high"


def test_sulfamethoxazole_label_reference_contraindicated_at_low_egfr():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 28}}
    meds = [_med("Bactrim DS tablet", "sulfamethoxazole")]
    report = build_renal_dose_report(meds, patient)
    assert report["adjustment_count"] == 1
    adj = report["adjustments"][0]
    assert adj["action"] == "contraindicated"
    assert adj["severity"] == "high"
    assert adj["renal_value"] == 28
    assert "28" in adj["how_to_adjust"]
    assert "below 30" in adj["how_to_adjust"].lower()


def test_sulfamethoxazole_moderate_renal_uses_clinician_friendly_guidance():
    seed_label_fixtures()
    patient = {"age": 76, "sex": "female", "labs": {"egfr": 42}}
    meds = [_med("TMP-SMX DS BID x7 days", "sulfamethoxazole")]
    report = build_renal_dose_report(meds, patient)
    assert report["adjustment_count"] == 1
    adj = report["adjustments"][0]
    how = adj["how_to_adjust"]
    assert "cannot be monitored" not in how.lower()
    assert "[Dosage and Administration]" not in how
    assert "eGFR 42" in how or "Review renal dosing" in how


def test_gabapentin_crcl_bands():
    seed_label_fixtures()
    patient = {
        "age": 80,
        "sex": "male",
        "labs": {"creatinine": 2.0},
        "vitals": {"weight_kg": 70},
    }
    meds = [_med("Gabapentin 600 mg TID", "gabapentin")]
    report = build_renal_dose_report(meds, patient)
    adj = report["adjustments"][0]
    assert adj["metric_used"] in {"crcl", "egfr"}
    assert adj["action"] in {"reduce_dose", "avoid", "contraindicated"}
    assert "mg" in adj["max_recommended_dose"]


def test_no_renal_labs():
    seed_label_fixtures()
    report = build_renal_dose_report([_med("Metformin", "metformin")], {})
    assert report["adjustment_count"] == 0
    assert "requires eGFR" in report["note"]
