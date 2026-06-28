"""FDA label lookup tests — parsed thresholds from DailyMed SPL fixtures."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_fda_label_lookup_dose.db")
_REFERENCES_DB = os.path.join(tempfile.gettempdir(), "openrx_test_fda_label_lookup_refs.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_REFERENCES_DB"] = _REFERENCES_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.services.optimization.guideline_labs import check_lab_based_rules
from backend.services.dosing import build_dose_adjustment_report
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def test_metformin_renal_not_duplicated_in_lab_json():
    seed_label_fixtures()
    patient = {"labs": {"egfr": 25}}
    meds = [_med("Metformin 500 mg daily", "metformin")]
    findings = check_lab_based_rules(meds, patient)
    assert findings == []


def test_metformin_renal_from_fda_label_engine():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 40}}
    meds = [_med("Metformin 1000 mg tablet", "metformin")]
    report = build_dose_adjustment_report(meds, patient)
    assert report["renal"]["adjustment_count"] >= 1
