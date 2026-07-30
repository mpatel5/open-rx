"""Tests for the Data Availability Layer.

Covers the clinical distinction between "no evidence of a problem" and
"no data to evaluate the problem": tri-state demographics, the completeness
engine, unable-to-assess dispositions, report wording, and MOS confidence.
"""

from __future__ import annotations

from backend.pipeline.workflow import extract_patient_context
from backend.services.data_availability import (
    AssessmentStatus,
    Availability,
    breastfeeding_status,
    build_data_completeness_report,
    has_renal_function,
    pregnancy_status,
)
from backend.services.optimization.optimized_regimen import build_recommended_regimen
from backend.services.reports.data_completeness_section import format_data_completeness
from backend.services.reports.formatter import format_prescriber_report
from backend.services.reports.mos_product import enrich_mos_payload, format_mos_hero


def _missing_labs_assessment() -> dict:
    return {
        "documented_labs": [],
        "computed_labs": [],
        "missing_labs": [
            {"lab": "inr", "label": "INR", "reason": "warfarin"},
            {"lab": "potassium", "label": "Potassium", "reason": "ACE/spironolactone"},
            {"lab": "creatinine", "label": "Creatinine or eGFR", "reason": "renal"},
        ],
    }


# ── Contract ────────────────────────────────────────────────────────────────

def test_assessment_status_unable_carries_reason_and_recommendation():
    status = AssessmentStatus.unable(
        reason="Missing renal function",
        recommendation="Obtain serum creatinine and eGFR",
        missing_inputs=["egfr"],
    )
    assert status.is_unable
    assert not status.is_assessable
    assert status.confidence == "low"
    d = status.to_dict()
    assert d["status"] == "unable_to_assess"
    assert d["missing_inputs"] == ["egfr"]


def test_assessment_status_assessed_and_not_applicable():
    assert AssessmentStatus.assessed().status is Availability.ASSESSED
    na = AssessmentStatus.not_applicable(reason="male patient")
    assert na.status is Availability.NOT_APPLICABLE
    assert not na.is_applicable


# ── Tri-state demographics ────────────────────────────────────────────────────

def test_pregnancy_status_tristate():
    assert pregnancy_status({"sex": "female", "age": 32, "pregnant": True}) == "pregnant"
    assert pregnancy_status({"sex": "female", "age": 32, "pregnant": False}) == "not_pregnant"
    assert pregnancy_status({"sex": "female", "age": 32, "pregnant": None}) == "unknown"
    # Not plausible → not applicable, so the engine never nags for it.
    assert pregnancy_status({"sex": "female", "age": 68, "pregnant": None}) == "not_applicable"
    assert pregnancy_status({"sex": "male", "age": 40, "pregnant": None}) == "not_applicable"


def test_breastfeeding_status_tristate():
    assert breastfeeding_status({"sex": "female", "breastfeeding": True}) == "breastfeeding"
    assert breastfeeding_status({"sex": "female", "age": 32, "breastfeeding": None}) == "unknown"
    assert breastfeeding_status({"sex": "male", "breastfeeding": None}) == "not_applicable"
    assert breastfeeding_status({"sex": "female", "age": 68, "breastfeeding": None}) == "not_applicable"


def test_has_renal_function():
    assert has_renal_function({"labs": {"egfr": 40}})
    assert has_renal_function({"labs": {"creatinine": 1.1}})
    assert not has_renal_function({"labs": {}})


# ── Parsing: UNKNOWN must never become True ────────────────────────────────────

def test_unknown_pregnancy_not_coerced_to_true_inline():
    patient = extract_patient_context("Sex: female\nAge: 32\nPregnant: UNKNOWN\nBreastfeeding: UNKNOWN")
    assert patient["pregnant"] is None
    assert patient["breastfeeding"] is None


def test_unknown_pregnancy_not_coerced_to_true_table():
    patient = extract_patient_context("Sex\nfemale\nAge\n32\nPregnant\nUNKNOWN")
    assert patient["pregnant"] is None


def test_explicit_yes_no_still_parse():
    assert extract_patient_context("Sex: female\nAge: 32\nPregnant: yes")["pregnant"] is True
    assert extract_patient_context("Sex: female\nAge: 32\nPregnant: No")["pregnant"] is False


# ── Completeness engine ───────────────────────────────────────────────────────

def test_completeness_flags_missing_and_blocked_analyses():
    patient = {
        "sex": "female", "age": 68, "pregnant": None, "breastfeeding": None,
        "labs": {}, "conditions": ["Atrial fibrillation"], "allergies": ["Penicillin"],
    }
    meds = [_med("warfarin")]
    report = build_data_completeness_report(meds, patient, _missing_labs_assessment())

    # Domain-based + clinically weighted: demographics/meds/diagnoses/allergies
    # present but labs (weight 0.50) missing → ~50%, not a misleading 0%.
    assert 0 < report["completeness_pct"] < 100
    # Labs carry 50% of the weight, so all-but-labs present lands at 50.
    assert report["completeness_pct"] == 50
    assert report["confidence_level"] == "low"  # critical labs missing
    assert report["complete"] is False
    domains = {d["domain"]: d["pct"] for d in report["domains"]}
    assert domains["Demographics"] == 100
    assert domains["Medications"] == 100
    assert domains["Diagnoses"] == 100
    assert domains["Labs"] == 0
    labels = {m["label"] for m in report["missing"]}
    assert {"INR", "Potassium", "Creatinine or eGFR"} <= labels
    # Age 68 → pregnancy and lactation not applicable, so neither is demanded.
    assert "Pregnancy status" not in labels
    assert "Breastfeeding status" not in labels
    assert "Renal dosing" in report["blocked_analyses"]
    assert "Anticoagulation monitoring" in report["blocked_analyses"]


def test_completeness_complete_record():
    patient = {
        "sex": "male", "age": 70, "labs": {"creatinine": 1.0},
        "conditions": ["Hypertension"], "allergies": [], "allergies_reviewed": True,
    }
    la = {
        "documented_labs": [{"lab": "creatinine", "label": "Creatinine"}],
        "computed_labs": [],
        "missing_labs": [],
    }
    report = build_data_completeness_report([_med("lisinopril")], patient, la)
    assert report["complete"] is True
    assert report["completeness_pct"] == 100
    assert report["reliability"] == "high"


# ── Unable-to-assess dispositions ─────────────────────────────────────────────

def _med(generic: str) -> dict:
    return {"status": "found", "generic_name": generic, "raw_name": generic.title(), "related": {"IN": [generic]}}


def test_metformin_review_when_renal_unknown():
    regimen = build_recommended_regimen(
        [_med("metformin")],
        patient={"sex": "female", "age": 68, "labs": {}},
    )
    row = next(r for r in regimen["regimen_plan"] if "metformin" in r["medication"].lower())
    assert row["action"] == "Review"
    assert "renal" in row["reason"].lower()


def test_spironolactone_review_when_potassium_unknown():
    regimen = build_recommended_regimen(
        [_med("spironolactone"), _med("lisinopril")],
        patient={"sex": "female", "age": 68, "labs": {}},
    )
    row = next(r for r in regimen["regimen_plan"] if "spironolactone" in r["medication"].lower())
    assert row["action"] == "Review"
    assert "potassium" in row["reason"].lower()


def test_missing_data_recommendation_labeled_openrx_review():
    regimen = build_recommended_regimen(
        [_med("metformin")],
        patient={"sex": "female", "age": 68, "labs": {}},
    )
    row = next(r for r in regimen["regimen_plan"] if "metformin" in r["medication"].lower())
    assert row["evidence"] == "OpenRx Clinical Assessment"
    assert row["evidence_tier"] == "Data-limited review"
    assert row.get("assessment_limited") is True
    assert "required patient information is unavailable" in (row.get("evidence_note") or "")


def test_continue_med_carries_assessment_limitation_when_labs_missing():
    regimen = build_recommended_regimen(
        [_med("lisinopril")],
        patient={"sex": "female", "age": 60, "labs": {}},
    )
    row = next(r for r in regimen["regimen_plan"] if "lisinopril" in r["medication"].lower())
    assert row["action"] == "Continue"
    limitation = row.get("assessment_limitation") or ""
    assert "renal" in limitation.lower()
    assert "potassium" in limitation.lower()


# ── Conflicting critical labs must block definitive dose changes ──────────────

def _conflicted_egfr_patient() -> dict:
    return {
        "sex": "female", "age": 71,
        "labs": {"egfr": 28, "creatinine": 1.4},
        "lab_observations": [
            {"lab": "egfr", "label": "eGFR", "value": 28},
            {"lab": "egfr", "label": "eGFR", "value": 72},
        ],
    }


def test_conflicting_egfr_downgrades_metformin_stop_to_urgent_review():
    regimen = build_recommended_regimen([_med("metformin")], patient=_conflicted_egfr_patient())
    row = next(r for r in regimen["regimen_plan"] if "metformin" in r["medication"].lower())
    assert row["action"] == "Review"
    assert row.get("data_conflicted") is True
    assert row.get("urgency_override") == "Immediate"
    reason = row["reason"]
    # States the conflict, the triggering value, and the verification requirement.
    assert "conflicting eGFR values" in reason
    assert "28 and 72" in reason
    assert "eGFR 28 triggered this concern" in reason
    assert "Verify current eGFR before changing therapy" in reason
    assert row["evidence"] == "OpenRx Clinical Assessment"
    assert row["confidence"] == "Low"


def test_unconflicted_egfr_still_yields_definitive_stop():
    patient = {"sex": "female", "age": 71, "labs": {"egfr": 28}}
    regimen = build_recommended_regimen([_med("metformin")], patient=patient)
    row = next(r for r in regimen["regimen_plan"] if "metformin" in r["medication"].lower())
    assert row["action"] == "Stop"
    assert not row.get("data_conflicted")


def test_minor_lab_discrepancy_does_not_block_dose_change():
    # Spread below the clinical-management threshold (15 for eGFR) is not a
    # contradiction; the definitive action stands.
    patient = {
        "sex": "female", "age": 71,
        "labs": {"egfr": 28},
        "lab_observations": [
            {"lab": "egfr", "label": "eGFR", "value": 28},
            {"lab": "egfr", "label": "eGFR", "value": 33},
        ],
    }
    regimen = build_recommended_regimen([_med("metformin")], patient=patient)
    row = next(r for r in regimen["regimen_plan"] if "metformin" in r["medication"].lower())
    assert row["action"] == "Stop"


def test_conflicting_potassium_downgrades_spironolactone_hold():
    patient = {
        "sex": "female", "age": 68,
        "labs": {"potassium": 5.4},
        "lab_observations": [
            {"lab": "potassium", "label": "Potassium", "value": 5.4},
            {"lab": "potassium", "label": "Potassium", "value": 4.1},
        ],
    }
    regimen = build_recommended_regimen(
        [_med("spironolactone"), _med("lisinopril")],
        patient=patient,
    )
    row = next(r for r in regimen["regimen_plan"] if "spironolactone" in r["medication"].lower())
    assert row["action"] == "Review"
    assert "conflicting potassium values" in row["reason"]


# ── Preventive care states (Unknown / Not documented / Declined / Completed) ──

def _influenza_card(patient: dict) -> dict:
    from backend.services.reports.preventive_care import build_preventive_care_report

    report = build_preventive_care_report(patient=patient, visit_date="2026-07-01")
    immun = report["personalized_immunizations"]
    cards = (immun.get("vaccines") or []) + (immun.get("completed_vaccines") or [])
    return next(c for c in cards if c["id"] == "influenza_vaccine")


def test_vaccine_status_unknown_when_no_immunization_data():
    card = _influenza_card({"sex": "female", "age": 70})
    assert card["status"] == "Unknown"


def test_vaccine_status_not_documented_when_other_records_present():
    patient = {
        "sex": "female", "age": 70,
        "preventive_care": {"immunizations": [
            {"id": "covid_booster", "status": "completed", "date": "2026-06-01"},
        ]},
    }
    card = _influenza_card(patient)
    assert card["status"] == "Not documented"


def test_vaccine_status_declined():
    patient = {
        "sex": "female", "age": 70,
        "preventive_care": {"immunizations": [
            {"id": "influenza_vaccine", "status": "declined"},
        ]},
    }
    card = _influenza_card(patient)
    assert card["status"] == "Patient declined"


def test_vaccine_status_completed():
    patient = {
        "sex": "female", "age": 70,
        "preventive_care": {"immunizations": [
            {"id": "influenza_vaccine", "status": "completed", "date": "2026-06-01"},
        ]},
    }
    card = _influenza_card(patient)
    assert card["checked"] is True
    assert "documented" in card["status"].lower()


# ── MOS confidence band ───────────────────────────────────────────────────────

def test_mos_marked_provisional_when_data_incomplete():
    patient = {"sex": "female", "age": 68, "labs": {}}
    dc = build_data_completeness_report([], patient, _missing_labs_assessment())
    mos = enrich_mos_payload({"score": 86.0, "components": {"Safety": 70}}, patient=patient, data_completeness=dc)
    assert mos["provisional"] is True
    assert mos["confidence"] == "low"
    assert mos["reliability"] in {"low", "moderate", "high"}
    hero = "\n".join(format_mos_hero(mos))
    assert "Assessment Confidence: Low" in hero
    assert "Recommendation Reliability:" in hero
    assert "Provisional" in hero


# ── Clinical risk vs assessment confidence ────────────────────────────────────

def test_clinical_risk_indeterminate_when_critical_labs_missing():
    from backend.services.reports.formatter import _format_executive_summary_block

    dc = build_data_completeness_report([], {"sex": "female", "age": 68, "labs": {}}, _missing_labs_assessment())
    summary = {"executive_summary": {"overall_risk_label": "LOW RISK"}}
    text = "\n".join(_format_executive_summary_block(summary, data_completeness=dc))
    assert "Clinical Risk: Unable to fully determine" in text
    assert "LOW RISK" not in text.split("Estimated risk on available data:")[0]
    assert "Assessment Confidence: Low" in text


def test_clinical_risk_plain_when_record_complete():
    from backend.services.reports.formatter import _format_executive_summary_block

    dc = {"missing": [], "confidence_level": "high", "blocked_analyses": []}
    summary = {"executive_summary": {"overall_risk_label": "LOW RISK"}}
    text = "\n".join(_format_executive_summary_block(summary, data_completeness=dc))
    assert "Overall Risk: LOW RISK" in text
    assert "Unable to fully determine" not in text


# ── Report section ────────────────────────────────────────────────────────────

def test_prescriber_report_shows_data_completeness_and_unknown_pregnancy():
    patient = {"sex": "female", "age": 34, "pregnant": None, "breastfeeding": None, "labs": {}}
    dc = build_data_completeness_report([], patient, _missing_labs_assessment())
    pipeline = {
        "patient": patient,
        "lab_assessment": _missing_labs_assessment(),
        "clinical_payload": {"data_completeness": dc},
        "medication_optimization_plan": {"medications": []},
        "findings_catalog": {},
        "executive_summary": {"optimization_score": 74},
    }
    report = format_prescriber_report(pipeline, detail_level="full")
    assert "Data Completeness" in report
    assert "Pregnancy status: Unknown" in report
    assert "could not be fully performed" in report
