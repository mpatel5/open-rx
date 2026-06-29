"""Tests for Phase 1 clinical engine increments (lactation parity, pregnancy doses, deprescribing v2, adult weight)."""

import os
import tempfile

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_phase1.db")
_DOSE_DB = os.path.join(tempfile.gettempdir(), "openrx_test_phase1_dose.db")
os.environ["OPENRX_REFERENCES_DB"] = _REF_DB
os.environ["OPENRX_DOSE_RULES_DB"] = _DOSE_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.reference_db import seed_reference_db
from backend.services.dosing.calculators import run_risk_calculators
from backend.services.dosing.override_engine import evaluate_guideline_overrides
from backend.services.optimization.deprescribing import build_deprescribing_report
from backend.services.safety.lactation import check_lactation_safety
from backend.services.safety.pregnancy_dosing import check_pregnancy_dosing
from backend.services.normalization.sig_parser import parse_medication_sig
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def _setup():
    seed_reference_db(force=True)
    seed_label_fixtures()


def test_lactation_label_scan_and_alternatives():
    _setup()
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg capsule", "lithium")]
    report = check_lactation_safety(medications=meds, patient=patient)
    assert report["lactation_finding_count"] >= 1
    curated = next(item for item in report["findings"] if item.get("rule_id") == "lithium_lactation")
    assert curated.get("therapeutic_alternatives") is None
    label_hits = [item for item in report["findings"] if item.get("match_type") == "label_lactation"]
    assert label_hits or curated.get("recommendation")


def test_lactation_codeine_has_alternatives():
    patient = {"breastfeeding": True}
    meds = [_med("Codeine 30 mg tablet", "codeine")]
    report = check_lactation_safety(meds, patient)
    finding = next(item for item in report["findings"] if item.get("rule_id") == "codeine_lactation")
    assert finding.get("therapeutic_alternatives")
    assert any("acetaminophen" in (alt.get("alternative") or "").lower() for alt in finding["therapeutic_alternatives"])


def test_pregnancy_warfarin_dose_suggestions():
    _setup()
    patient = {"pregnant": True, "pregnancy_trimester": 1}
    sig = parse_medication_sig("Warfarin 5 mg tablet", ["Take 1 tablet by mouth daily"])
    meds = [_med("Warfarin 5 mg tablet", "warfarin", sig)]
    report = check_pregnancy_dosing(meds, patient)
    finding = next(item for item in report["findings"] if item["rule_id"] == "pregnancy_warfarin_first_trimester")
    assert finding.get("dose_suggestions")
    assert finding["dose_suggestions"][0]["starting_dose"]
    assert finding.get("therapeutic_alternatives")
    assert any("enoxaparin" in (alt.get("alternative") or "").lower() for alt in finding["therapeutic_alternatives"])


def test_pregnancy_hypertension_structured_dose():
    patient = {"pregnant": True}
    meds = [_med("Lisinopril 10 mg tablet", "lisinopril")]
    report = check_pregnancy_dosing(meds, patient)
    finding = next(item for item in report["findings"] if item["rule_id"] == "pregnancy_chronic_hypertension")
    assert any("labetalol" in item["alternative"].lower() for item in finding["dose_suggestions"])
    assert finding.get("therapeutic_alternatives")


def test_deprescribing_duplicate_sedating_prn():
    patient = {"age": 72}
    zolpidem = _med("Zolpidem 10 mg tablet", "zolpidem")
    zolpidem["sig"] = parse_medication_sig(
        "Zolpidem 10 mg tablet",
        ["Take 1 tablet by mouth at bedtime as needed for sleep"],
    )
    diphen = _med("Diphenhydramine 25 mg capsule", "diphenhydramine")
    diphen["sig"] = parse_medication_sig(
        "Diphenhydramine 25 mg capsule",
        ["Take 1 capsule by mouth at bedtime as needed"],
    )
    report = build_deprescribing_report([zolpidem, diphen], patient)
    assert any(item["rule_id"] == "stopp_duplicate_sedating_prn" for item in report["findings"])


def test_deprescribing_start_statin_ascvd():
    patient = {"age": 58, "conditions": ["coronary artery disease"]}
    meds = [_med("Aspirin 81 mg tablet", "aspirin")]
    report = build_deprescribing_report(meds, patient)
    assert any(item["rule_id"] == "start_statin_ascvd" for item in report["findings"])


def test_deprescribing_start_anticoag_af():
    patient = {"age": 76, "conditions": ["atrial fibrillation"]}
    meds = [_med("Metoprolol 50 mg tablet", "metoprolol")]
    risk = run_risk_calculators({**patient, "sex": "female"}, meds)
    report = build_deprescribing_report(meds, patient, risk_calculators=risk)
    assert any(item["rule_id"] == "start_anticoag_af" for item in report["findings"])


def test_deprescribing_start_anticoag_af_does_not_fire_with_warfarin():
    patient = {"age": 76, "sex": "female", "conditions": ["atrial fibrillation"]}
    meds = [
        {
            "status": "found",
            "generic_name": "warfarin",
            "raw_name": "Warfarin 5 mg",
            "related": {"IN": ["warfarin"]},
            "related_concepts": ["Vitamin K Epoxide Reductase Inhibitors"],
        }
    ]
    risk = run_risk_calculators({**patient, "sex": "female"}, meds)
    report = build_deprescribing_report(meds, patient, risk_calculators=risk)
    assert not any(item["rule_id"] == "start_anticoag_af" for item in report["findings"])


def test_enoxaparin_weight_per_dose_cap():
    _setup()
    patient = {"vitals": {"weight_kg": 60}}
    sig = parse_medication_sig(
        "Enoxaparin 80 mg injection",
        ["Inject 80 mg subcutaneously every 12 hours"],
    )
    meds = [_med("Enoxaparin 80 mg injection", "enoxaparin", sig)]
    report = evaluate_guideline_overrides(meds, patient)
    weight = report["weight_based"]
    assert weight["adjustment_count"] >= 1
    assert weight["adjustments"][0]["dose_check"]["status"] == "exceeds_limit"


def test_gentamicin_mg_kg_daily_cap():
    _setup()
    patient = {"vitals": {"weight_kg": 70}}
    sig = parse_medication_sig(
        "Gentamicin 80 mg injection",
        ["80 mg intravenously every 8 hours"],
    )
    sig["estimated_daily_dose_mg"] = 560
    meds = [_med("Gentamicin 80 mg injection", "gentamicin", sig)]
    report = evaluate_guideline_overrides(meds, patient)
    weight = report["weight_based"]
    assert weight["adjustment_count"] >= 1
