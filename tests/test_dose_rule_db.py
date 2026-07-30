"""Tests for openrx_dose_rules.db and unified dose rule engine."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_dose_rules.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.data.dose_rules_catalog import CATALOG_VERSION, load_seed_ingredients
from backend.dose_rule_db import dose_rule_db_stats, ensure_dose_rule_db, load_dose_rules, seed_dose_rule_db
from backend.services.dosing import build_dose_adjustment_report, evaluate_label_dose_rules
from backend.services.normalization.sig_parser import parse_medication_sig
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def test_seed_ingredients_list():
    ingredients = load_seed_ingredients()
    assert len(ingredients) >= 40


def test_catalog_and_seed():
    seed_label_fixtures()
    stats = seed_dose_rule_db(enrich_dailymed=False)
    assert stats["catalog_version"] == CATALOG_VERSION
    assert stats["rule_count"] >= 5
    assert stats.get("by_source", {}).get("dailymed_spl", 0) >= 5


def test_engine_renal_metformin():
    seed_label_fixtures()
    sig = parse_medication_sig("Metformin 1000 mg", ["Take twice daily"])
    sig["strength_mg"] = 1000
    sig["frequency"] = "BID"
    sig["estimated_daily_dose_mg"] = 2000
    patient = {"age": 65, "sex": "female", "labs": {"egfr": 40}}
    meds = [_med("Metformin 1000 mg BID", "metformin", sig)]
    report = evaluate_label_dose_rules(meds, patient)
    assert report["renal"]["adjustment_count"] >= 1
    assert any(a.get("dose_check", {}) and a["dose_check"].get("status") == "exceeds_limit"
               for a in report["renal"]["adjustments"])


def test_unified_report_structure():
    seed_label_fixtures()
    patient = {"age": 72, "labs": {"inr": 3.8}, "conditions": ["Atrial fibrillation"]}
    meds = [_med("Warfarin 5 mg daily", "warfarin")]
    report = build_dose_adjustment_report(meds, patient)
    assert "label_sourced" in report
    assert "overrides" in report
    assert "catalog" in report["label_sourced"]
    assert "pharmacogenomics" in report
    assert "coverage_note" in report
    assert "CPIC" in report["coverage_note"]


def test_load_rules_by_family():
    seed_label_fixtures()
    renal = load_dose_rules("renal")
    assert len(renal) >= 1
    assert all(r["source"] == "dailymed_spl" for r in renal)
