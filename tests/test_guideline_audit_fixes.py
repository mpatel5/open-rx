"""Regression tests for API-only clinical mode (CPIC PGx + FDA labels)."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_guideline_audit_dose.db")
_REFERENCES_DB = os.path.join(tempfile.gettempdir(), "openrx_test_guideline_audit_refs.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_REFERENCES_DB"] = _REFERENCES_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.services.dosing import evaluate_guideline_overrides
from backend.services.optimization.guidelines import check_guideline_adherence
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def _override_rule_ids(report: dict, family: str) -> set[str]:
    return {item["rule_id"] for item in report[family]["adjustments"]}


def test_society_guideline_rules_without_routed_conditions():
    patient = {"age": 68, "conditions": ["Seasonal allergic rhinitis"]}
    meds = [_med("Cetirizine 10 mg daily", "cetirizine")]
    result = check_guideline_adherence(meds, patient)
    assert result["guideline_finding_count"] == 0
    assert result["catalog"]["access_model"] == "api_only"


def test_pgx_clopidogrel_from_cpic_catalog():
    seed_label_fixtures()
    patient = {"pharmacogenomics": {"cyp2c19_poor_metabolizer": True}}
    report = evaluate_guideline_overrides(
        [_med("Clopidogrel 75 mg daily", "clopidogrel")],
        patient,
    )
    assert "pgx_cyp2c19_poor_metabolizer_clopidogrel" in _override_rule_ids(
        report, "pharmacogenomics"
    )
    adj = report["pharmacogenomics"]["adjustments"][0]
    assert adj["action"] == "switch_therapy"
