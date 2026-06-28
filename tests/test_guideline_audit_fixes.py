"""Regression tests for guideline audit fixes (RxClass + ingredient-scoped rules)."""

import os
import tempfile

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_guideline_audit_dose.db")
_GUIDELINE_DB = os.path.join(tempfile.gettempdir(), "openrx_test_guideline_audit_overrides.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_GUIDELINE_OVERRIDE_DB"] = _GUIDELINE_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.pipeline.dosing import evaluate_guideline_overrides
from backend.pipeline.guidelines import check_guideline_adherence
from backend.pipeline.sig_parser import parse_medication_sig
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def _finding_ids(result: dict) -> set[str]:
    return {item["rule_id"] for item in result["findings"]}


def _override_rule_ids(report: dict, family: str) -> set[str]:
    return {item["rule_id"] for item in report[family]["adjustments"]}


def test_copd_saba_only_flags_missing_maintenance():
    patient = {"age": 68, "conditions": ["COPD"]}
    meds = [_med("Albuterol HFA 2 puffs PRN", "albuterol")]
    result = check_guideline_adherence(meds, patient)
    assert "copd_saba_only_suboptimal" in _finding_ids(result)


def test_copd_saba_with_laba_does_not_flag_saba_only():
    patient = {"age": 68, "conditions": ["COPD"]}
    meds = [
        _med("Albuterol HFA 2 puffs PRN", "albuterol"),
        _med("Salmeterol 50 mcg BID", "salmeterol"),
    ]
    result = check_guideline_adherence(meds, patient)
    assert "copd_saba_only_suboptimal" not in _finding_ids(result)


def test_pediatric_aspirin_flags_salicylate():
    patient = {"age": 10}
    meds = [_med("Aspirin 81 mg chewable", "aspirin")]
    result = check_guideline_adherence(meds, patient)
    assert "pediatric_aspirin_avoid" in _finding_ids(result)


def test_hf_hydralazine_missing_only_when_therapy_absent():
    patient = {
        "age": 58,
        "conditions": ["heart failure with reduced ejection fraction", "Black patient"],
    }
    missing = check_guideline_adherence([_med("Carvedilol 25 mg BID", "carvedilol")], patient)
    assert "hf_hydralazine_nitrate_missing" in _finding_ids(missing)

    with_hydralazine = check_guideline_adherence(
        [
            _med("Carvedilol 25 mg BID", "carvedilol"),
            _med("Hydralazine 25 mg TID", "hydralazine"),
        ],
        patient,
    )
    assert "hf_hydralazine_nitrate_missing" not in _finding_ids(with_hydralazine)


def test_geriatric_simvastatin_rule_is_ingredient_scoped():
    seed_label_fixtures()
    patient = {"age": 72}
    sig = parse_medication_sig(
        "Simvastatin 40 mg tablet",
        ["Take 1 tablet by mouth once daily"],
    )
    simvastatin_report = evaluate_guideline_overrides(
        [_med("Simvastatin 40 mg daily", "simvastatin", sig)],
        patient,
    )
    assert "geriatric_simvastatin" in _override_rule_ids(simvastatin_report, "geriatric")

    atorvastatin_report = evaluate_guideline_overrides(
        [_med("Atorvastatin 40 mg daily", "atorvastatin", sig)],
        patient,
    )
    assert "geriatric_simvastatin" not in _override_rule_ids(atorvastatin_report, "geriatric")


def test_apixaban_reduction_is_ingredient_scoped():
    seed_label_fixtures()
    patient = {
        "age": 82,
        "vitals": {"weight_kg": 55},
        "labs": {"creatinine": 1.6},
    }
    apixaban_report = evaluate_guideline_overrides(
        [_med("Apixaban 5 mg BID", "apixaban")],
        patient,
    )
    apixaban_rules = _override_rule_ids(apixaban_report, "weight_based")
    assert "apixaban_reduction" in apixaban_rules

    rivaroxaban_report = evaluate_guideline_overrides(
        [_med("Rivaroxaban 20 mg daily", "rivaroxaban")],
        patient,
    )
    assert "apixaban_reduction" not in _override_rule_ids(rivaroxaban_report, "weight_based")

    adj = next(
        item
        for item in apixaban_report["weight_based"]["adjustments"]
        if item["rule_id"] == "apixaban_reduction"
    )
    assert adj["medication"] == "apixaban"
