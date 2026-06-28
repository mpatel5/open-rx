"""Tests for pediatric mg/kg and TDM dose adjustment modules."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_pediatric_tdm.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.services.dosing import (
    build_dose_adjustment_report,
    build_pediatric_dose_report,
    build_renal_dose_report,
    build_tdm_dose_report,
    parse_dosing_excerpt,
    parse_renal_bands,
)
from backend.services.normalization.sig_parser import parse_medication_sig
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def test_pediatric_acetaminophen_exceeds():
    seed_label_fixtures()
    sig = parse_medication_sig(
        "Acetaminophen 160 mg/5 mL",
        ["Give 10 mL by mouth every 4 hours"],
    )
    sig["strength_mg"] = 320
    sig["units_per_dose"] = 1.0
    sig["frequency"] = "QID"
    sig["estimated_daily_dose_mg"] = 1280

    patient = {"age": 4, "vitals": {"weight_kg": 16}}
    meds = [_med("Acetaminophen suspension", "acetaminophen", sig)]
    report = build_pediatric_dose_report(meds, patient)
    assert report["adjustment_count"] == 1
    assert report["adjustments"][0]["dose_check"]["status"] == "exceeds_limit"


def test_pediatric_skipped_for_adult():
    seed_label_fixtures()
    patient = {"age": 40, "vitals": {"weight_kg": 70}}
    meds = [_med("Amoxicillin 500 mg BID", "amoxicillin")]
    report = build_pediatric_dose_report(meds, patient)
    assert report["adjustment_count"] == 0
    assert "Pediatric" in report["note"]


def test_tdm_digoxin_high():
    seed_label_fixtures()
    patient = {"labs": {"digoxin_level": 1.8}}
    meds = [_med("Digoxin 0.125 mg daily", "digoxin")]
    report = build_tdm_dose_report(meds, patient)
    assert report["adjustment_count"] == 1
    adj = report["adjustments"][0]
    assert adj["level_classification"] == "above_range"
    assert adj["action"] == "reduce_dose"
    assert adj["severity"] == "high"


def test_tdm_vancomycin_low():
    seed_label_fixtures()
    patient = {"labs": {"vancomycin_trough": 8.0}}
    meds = [_med("Vancomycin IV", "vancomycin")]
    report = build_tdm_dose_report(meds, patient)
    assert report["adjustments"][0]["level_classification"] == "below_range"
    assert report["adjustments"][0]["action"] == "increase_dose"


def test_tdm_lithium_toxic():
    seed_label_fixtures()
    patient = {"labs": {"lithium_level": 1.8}}
    meds = [_med("Lithium 300 mg BID", "lithium")]
    report = build_tdm_dose_report(meds, patient)
    assert report["adjustments"][0]["level_classification"] == "toxic"
    assert report["adjustments"][0]["severity"] == "high"


def test_full_report_includes_pediatric_and_tdm():
    seed_label_fixtures()
    sig = parse_medication_sig("Amoxicillin 400 mg", ["Take 5 mL twice daily"])
    sig["strength_mg"] = 400
    sig["frequency"] = "BID"
    sig["estimated_daily_dose_mg"] = 800

    patient = {
        "age": 6,
        "vitals": {"weight_kg": 20},
        "labs": {"digoxin_level": 0.7},
    }
    meds = [
        _med("Amoxicillin 400 mg BID", "amoxicillin", sig),
        _med("Digoxin 0.125 mg daily", "digoxin"),
    ]
    report = build_dose_adjustment_report(meds, patient)
    assert "pediatric" in report
    assert "tdm" in report
    assert report["pediatric"]["adjustment_count"] >= 1
    assert report["tdm"]["adjustment_count"] >= 1
