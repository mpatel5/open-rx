"""Tests for Tier 2–5 dose adjustment modules."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_tier_dosing.db")
_REFERENCES_DB = os.path.join(tempfile.gettempdir(), "openrx_test_tier_refs.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_REFERENCES_DB"] = _REFERENCES_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.services.dosing import build_dose_adjustment_report
from backend.services.dosing.lab import corrected_calcium, enrich_electrolyte_labs
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def test_corrected_calcium():
    assert corrected_calcium(8.0, 2.0) == 9.6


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


def test_tdm_phenytoin_high():
    seed_label_fixtures()
    patient = {"labs": {"phenytoin_level": 22.0}}
    meds = [_med("Phenytoin 300 mg daily", "phenytoin")]
    report = build_dose_adjustment_report(meds, patient)
    assert report["tdm"]["adjustments"][0]["level_classification"] == "above_range"


def test_enrich_corrected_calcium():
    patient = enrich_electrolyte_labs({"labs": {"calcium": 8.2, "albumin": 2.5}})
    assert patient["labs"]["corrected_calcium"] == 9.4
