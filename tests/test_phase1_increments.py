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
from backend.services.intelligence.families.deprescribing import build_deprescribing_report
from backend.services.clinical.lactation_detection import detect_lactation_guidance
from backend.services.clinical.reproductive_safety_detection import build_reproductive_safety_report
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
    from unittest.mock import patch

    sections = {
        "lactation": [
            "Lithium is excreted into human milk. Monitor the infant closely."
        ],
        "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=fixture-lithium",
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value=sections,
    ):
        report = detect_lactation_guidance(medications=meds, patient=patient)
    assert report["lactation_finding_count"] >= 1
    assert all(item.get("match_type") != "lactation_rule" for item in report["findings"])
    assert all("Lactation safety catalog" not in str(item.get("source") or "") for item in report["findings"])
    label_hits = [item for item in report["findings"] if item.get("match_type") == "label_lactation"]
    assert label_hits
    assert label_hits[0].get("source") == "FDA DailyMed SPL"


def test_lactation_codeine_has_alternatives():
    patient = {"breastfeeding": True}
    meds = [_med("Codeine 30 mg tablet", "codeine")]
    from unittest.mock import patch

    lactmed = {
        "found": True,
        "summary_of_use": "Codeine is not recommended while breastfeeding.",
        "summary_excerpt": "Codeine is not recommended while breastfeeding.",
        "severity": "high",
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501922/",
        "database_url": "https://www.ncbi.nlm.nih.gov/books/NBK501922/",
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=lactmed,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        report = detect_lactation_guidance(meds, patient)
    finding = next(item for item in report["findings"] if item.get("match_type") == "lactmed_record")
    assert finding.get("therapeutic_alternatives")
    assert any("acetaminophen" in (alt.get("alternative") or "").lower() for alt in finding["therapeutic_alternatives"])


def test_pregnancy_warfarin_dose_suggestions():
    _setup()
    patient = {"pregnant": True, "pregnancy_trimester": 1}
    sig = parse_medication_sig("Warfarin 5 mg tablet", ["Take 1 tablet by mouth daily"])
    meds = [_med("Warfarin 5 mg tablet", "warfarin", sig)]
    mtb = {
        "found": True,
        "pregnancy_summary": "Warfarin can cause birth defects.",
        "pregnancy_excerpt": "Warfarin can cause birth defects.",
        "pregnancy_severity": "high",
        "reference_url": "https://mothertobaby.org/fact-sheets/warfarin/",
        "database_url": "https://mothertobaby.org/fact-sheets/warfarin/",
    }
    from unittest.mock import patch
    with patch(
        "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        # Keep offline / MotherToBaby-primary (CI must not hit live NLM).
        "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
        return_value=None,
    ):
        report = build_reproductive_safety_report(meds, patient)
    finding = next(item for item in report["findings"] if item.get("match_type") == "mothertobaby_record")
    assert finding.get("source") == "MotherToBaby"
    assert "Pregnancy dosing catalog" not in str(finding.get("source") or "")
    assert finding.get("therapeutic_alternatives")
    assert any("enoxaparin" in (alt.get("alternative") or "").lower() for alt in finding["therapeutic_alternatives"])


def test_pregnancy_hypertension_structured_dose():
    patient = {"pregnant": True}
    meds = [_med("Lisinopril 10 mg tablet", "lisinopril")]
    mtb = {
        "found": True,
        "pregnancy_summary": "ACE inhibitors are not recommended in pregnancy.",
        "pregnancy_excerpt": "ACE inhibitors are not recommended in pregnancy.",
        "pregnancy_severity": "high",
        "reference_url": "https://mothertobaby.org/fact-sheets/lisinopril/",
        "database_url": "https://mothertobaby.org/fact-sheets/lisinopril/",
    }
    from unittest.mock import patch
    with patch(
        "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        # Keep this unit test offline and MotherToBaby-primary (no live NLM).
        "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
        return_value=None,
    ):
        report = build_reproductive_safety_report(meds, patient)
    finding = next(item for item in report["findings"] if item.get("match_type") == "mothertobaby_record")
    assert finding.get("therapeutic_alternatives")
    assert any("labetalol" in item["alternative"].lower() for item in finding["therapeutic_alternatives"])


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
    report = build_deprescribing_report(patient=patient, medications=[zolpidem, diphen])
    assert any(item["rule_id"] == "stopp_duplicate_sedating_prn" for item in report["findings"])


def test_deprescribing_start_statin_ascvd():
    patient = {"age": 58, "conditions": ["coronary artery disease"]}
    meds = [_med("Aspirin 81 mg tablet", "aspirin")]
    report = build_deprescribing_report(patient=patient, medications=meds)
    assert any(item["rule_id"] == "start_statin_ascvd" for item in report["findings"])


def test_deprescribing_start_anticoag_af():
    patient = {"age": 76, "conditions": ["atrial fibrillation"]}
    meds = [_med("Metoprolol 50 mg tablet", "metoprolol")]
    risk = run_risk_calculators({**patient, "sex": "female"}, meds)
    report = build_deprescribing_report(patient=patient, medications=meds, risk_calculators=risk)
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
    report = build_deprescribing_report(patient=patient, medications=meds, risk_calculators=risk)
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
