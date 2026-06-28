"""Tests for sig parsing and unified dose adjustment report."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_dose_adjustments.db")
_REFERENCES_DB = os.path.join(tempfile.gettempdir(), "openrx_test_guideline_overrides.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_REFERENCES_DB"] = _REFERENCES_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.services.dosing import build_dose_adjustment_report
from backend.pipeline.workflow import _extract_medication_blocks
from backend.services.normalization.sig_parser import parse_medication_sig
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med

SAMPLE_TEXT = """
Current Medications

1. Metformin 1000 mg tablet
   Take 1 tablet by mouth twice daily

2. Zolpidem 10 mg tablet
   Take 1 tablet by mouth at bedtime as needed
"""


def test_sig_parser_bid():
    sig = parse_medication_sig(
        "Metformin 1000 mg tablet",
        ["Take 1 tablet by mouth twice daily"],
    )
    assert sig["strength_mg"] == 1000
    assert sig["frequency"] == "BID"
    assert sig["estimated_daily_dose_mg"] == 2000


def test_structured_med_blocks():
    blocks = _extract_medication_blocks(SAMPLE_TEXT)
    assert len(blocks) == 2
    assert blocks[0]["sig"]["estimated_daily_dose_mg"] == 2000


def test_renal_metformin_in_full_report():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 40}}
    sig = parse_medication_sig(
        "Metformin 1000 mg tablet",
        ["Take 1 tablet by mouth twice daily"],
    )
    meds = [_med("Metformin 1000 mg tablet", "metformin", sig)]
    report = build_dose_adjustment_report(meds, patient)
    renal = report["renal"]
    assert renal["adjustment_count"] >= 1
    assert renal["adjustments"][0]["dose_check"]["status"] == "exceeds_limit"

