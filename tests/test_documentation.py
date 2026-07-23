"""Tests for role-specific documentation renderers.

Verifies the 'one engine, many notes' thesis: the same pipeline result projects
into pharmacist/physician/patient documentation, and missing + conflicting data
is represented honestly in every rendering.
"""

from __future__ import annotations

import pytest

from backend.services.data_availability.consistency import build_consistency_report
from backend.services.documentation import NOTE_RENDERERS, render_note


def _pipeline_result() -> dict:
    return {
        "patient": {
            "age": 68,
            "sex": "female",
            "conditions": ["Type 2 diabetes", "Atrial fibrillation"],
            "allergies": ["Penicillin"],
        },
        "medications": [
            {"generic_name": "warfarin", "raw_name": "Warfarin 5 mg", "status": "found"},
            {"generic_name": "ibuprofen", "raw_name": "Ibuprofen 400 mg", "status": "found"},
            {"generic_name": "metformin", "raw_name": "Metformin 1000 mg", "status": "found"},
        ],
        "lab_assessment": {
            "documented_labs": [],
            "computed_labs": [],
            "missing_labs": [
                {"lab": "inr", "label": "INR"},
                {"lab": "creatinine", "label": "Creatinine or eGFR"},
            ],
        },
        "findings_catalog": {
            "f1": {
                "finding_type": "interaction",
                "medication": "warfarin",
                "headline": "Warfarin + NSAID bleeding risk",
                "clinical_reason": "Concurrent NSAID increases bleeding risk",
                "severity": "high",
                "recommendation": "Discontinue ibuprofen",
            }
        },
        "clinical_payload": {
            "medication_dispositions": [
                {"medication": "Metformin", "disposition": "Review", "reason": "Unable to verify renal dosing"},
            ],
            "data_completeness": {
                "completeness_pct": 50,
                "confidence_level": "low",
                "reliability": "low",
                "missing": [
                    {"key": "inr", "label": "INR", "recommendation": "Obtain INR"},
                    {"key": "creatinine", "label": "Creatinine or eGFR", "recommendation": "Obtain creatinine/eGFR"},
                ],
            },
            "data_consistency": {"conflicts": []},
        },
    }


def test_pharmacist_soap_projects_dtps_and_missing_data():
    note = render_note(_pipeline_result(), "pharmacist-soap")
    assert "PHARMACIST SOAP NOTE" in note
    assert "Drug Therapy Problem #1" in note
    assert "Warfarin + NSAID bleeding risk" in note
    assert "INR: unavailable" in note                # O reflects missing data
    assert "Obtain INR" in note                        # P gathers missing data
    assert "assessment confidence low" in note.lower()


def test_physician_soap_alias_matches_clinical_note():
    note = render_note(_pipeline_result(), "physician-soap")
    assert note == render_note(_pipeline_result(), "clinical-note")
    assert "CLINICAL NOTE" in note
    assert "A — Assessment" in note
    assert "Type 2 diabetes" in note


def test_patient_education_is_plain_language():
    note = render_note(_pipeline_result(), "patient-education")
    assert "YOUR MEDICATION SUMMARY" in note
    assert "What we're changing" in note
    assert "Questions to ask" in note
    assert "missing" in note.lower()


def test_unknown_note_type_raises():
    with pytest.raises(ValueError):
        render_note(_pipeline_result(), "not-a-note")


def test_all_renderers_registered():
    expected = {
        "clinical-note",
        "physician-soap",
        "assessment-plan",
        "clinical-summary",
        "mtm-note",
        "medication-review",
        "pharmacist-soap",
        "patient-education",
    }
    assert set(NOTE_RENDERERS) == expected


def test_clinical_note_default_renderer():
    note = render_note(_pipeline_result(), "clinical-note")
    assert "CLINICAL NOTE" in note
    assert "S — Subjective" in note
    assert "A — Assessment" in note
    assert "P — Plan" in note


def test_mtm_note_renderer():
    note = render_note(_pipeline_result(), "mtm-note")
    assert "MEDICATION THERAPY MANAGEMENT" in note
    assert "Issues identified" in note


def test_assessment_plan_renderer():
    note = render_note(_pipeline_result(), "assessment-plan")
    assert "ASSESSMENT & PLAN" in note
    assert "Subjective" not in note


# ── Consistency engine ────────────────────────────────────────────────────────

def _med(generic: str, raw: str) -> dict:
    return {"generic_name": generic, "raw_name": raw, "status": "found"}


def test_duplicate_dose_conflict_detected():
    report = build_consistency_report(
        [_med("metformin", "Metformin 500 mg BID"), _med("metformin", "Metformin 1000 mg BID")],
        {"conditions": ["Type 2 diabetes"]},
    )
    assert report["conflict_count"] == 1
    conflict = report["conflicts"][0]
    assert conflict["type"] == "duplicate_dose"
    assert conflict["severity"] == "high"
    assert "500 mg BID" in conflict["issue"] and "1000 mg BID" in conflict["issue"]


def test_conflicting_lab_detected_and_graded():
    patient = {
        "conditions": ["CKD"],
        "lab_observations": [
            {"lab": "egfr", "label": "eGFR", "value": 28},
            {"lab": "egfr", "label": "eGFR", "value": 72},
        ],
    }
    report = build_consistency_report([], patient)
    assert report["conflict_count"] == 1
    conflict = report["conflicts"][0]
    assert conflict["type"] == "conflicting_lab"
    assert conflict["severity"] == "high"  # 44-point eGFR spread crosses threshold
    assert conflict["values"] == [28.0, 72.0]
    assert "conflicting values" in conflict["issue"]


def test_dated_lab_discordance_includes_dates_in_issue():
    patient = {
        "lab_observations": [
            {"lab": "creatinine", "label": "Creatinine", "value": 2.1, "date": "03/2026"},
            {"lab": "creatinine", "label": "Creatinine", "value": 0.9, "date": "06/2026"},
        ],
    }
    report = build_consistency_report([], patient)
    conflict = report["conflicts"][0]
    assert conflict["type"] == "conflicting_lab"
    assert "discordant values over time" in conflict["issue"]
    assert "2.1 on 03/2026" in conflict["issue"]
    assert "0.9 on 06/2026" in conflict["issue"]
    assert "different dates" in conflict["recommendation"]


def test_unindicated_medication_detected():
    report = build_consistency_report(
        [_med("levothyroxine", "Levothyroxine 75 mcg")],
        {"conditions": ["Hypertension"]},
    )
    assert any(c["type"] == "unindicated_medication" for c in report["conflicts"])


def test_no_false_positive_when_indication_present():
    report = build_consistency_report(
        [_med("levothyroxine", "Levothyroxine 75 mcg")],
        {"conditions": ["Hypothyroidism"]},
    )
    assert not any(c["type"] == "unindicated_medication" for c in report["conflicts"])


def test_no_unindicated_flag_when_no_diagnoses_documented():
    # With zero diagnoses, this is a completeness gap, not a consistency conflict.
    report = build_consistency_report(
        [_med("levothyroxine", "Levothyroxine 75 mcg")],
        {"conditions": []},
    )
    assert not any(c["type"] == "unindicated_medication" for c in report["conflicts"])
