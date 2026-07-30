"""Tests for DailyMed SPL dose rule extraction."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_dose_parser.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.dose_rule_db import seed_dose_rule_db
from backend.services.dosing.parser import (
    parse_apixaban_dose_reduction_criteria,
    parse_dosing_excerpt,
    parse_interaction_max_daily_mg,
    parse_renal_bands,
)
from tests.dose_rule_fixtures import LABEL_EXCERPTS, seed_label_fixtures

METFORMIN_EXCERPT = LABEL_EXCERPTS["metformin"]
GENTAMICIN_EXCERPT = """
[Dosage and Administration] Gentamicin injection. Renal function should be monitored. In patients with
CrCl 30 to 59 mL/min, increase dosing interval to every 36 to 48 hours. CrCl less than 30 mL/min:
increase dosing interval to every 48 to 72 hours and monitor serum levels.
"""
AMOXICILLIN_PEDS = LABEL_EXCERPTS["amoxicillin"]


def test_parse_metformin_egfr_bands():
    rules = parse_dosing_excerpt(METFORMIN_EXCERPT, "metformin", "https://example.com")
    assert len(rules) == 1
    bands = rules[0]["payload"]["bands"]
    assert any(b.get("min") == 30 and b.get("max") == 45 for b in bands)
    assert rules[0]["source"] == "dailymed_spl"


def test_parse_gentamicin_crcl_bands():
    bands = parse_renal_bands(GENTAMICIN_EXCERPT)
    assert len(bands) >= 1
    assert any(b.get("action") == "extend_interval" for b in bands)


def test_parse_pediatric_mg_kg():
    rules = parse_dosing_excerpt(AMOXICILLIN_PEDS, "amoxicillin")
    assert any(r["family"] == "pediatric" for r in rules)


def test_parse_tdm_digoxin():
    rules = parse_dosing_excerpt(LABEL_EXCERPTS["digoxin"], "digoxin")
    assert any(r["family"] == "tdm" for r in rules)


def test_seed_with_label_fixtures():
    seed_label_fixtures()
    stats = seed_dose_rule_db(enrich_dailymed=False)
    assert stats.get("by_source", {}).get("dailymed_spl", 0) >= 5


APIXABAN_DOSAGE = """
Reduce dose to 2.5 mg twice daily if patient has any two of the following:
age ≥80 years, body weight ≤60 kg, or serum creatinine ≥1.5 mg/dL.
"""

SIMVASTATIN_INTERACTION = """
Do not exceed simvastatin 20 mg daily when used concomitantly with a strong CYP3A4 inhibitor.
"""


def test_parse_apixaban_dose_reduction_criteria():
    criteria = parse_apixaban_dose_reduction_criteria(APIXABAN_DOSAGE)
    assert criteria["age_threshold"] == 80
    assert criteria["weight_kg_threshold"] == 60
    assert criteria["creatinine_mg_dl_threshold"] == 1.5
    assert criteria["min_criteria"] == 2
    assert criteria["max_recommended_dose"] == "2.5 mg PO BID"


def test_parse_simvastatin_interaction_cap():
    assert parse_interaction_max_daily_mg(SIMVASTATIN_INTERACTION) == 20.0
