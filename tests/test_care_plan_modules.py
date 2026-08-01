"""Tests for monitoring care plan and preventive care report modules."""

from __future__ import annotations

import json
from pathlib import Path

from backend.services.reports.monitoring_care_plan import (
    build_monitoring_care_plan,
    format_monitoring_care_plan_text,
)
from backend.services.reports.preventive_care import (
    build_preventive_care_report,
    format_preventive_care_text,
)


def _robert_regimen():
    return {
        "regimen_plan": [
            {"medication": "Warfarin", "action": "Continue", "reason": "AF"},
            {"medication": "Simvastatin", "action": "Stop", "reason": "Duplicate statin therapy"},
            {"medication": "Ibuprofen", "action": "Replace", "reason": "Bleeding risk"},
            {"medication": "Empagliflozin", "action": "Add", "reason": "SGLT2 for CKD"},
            {"medication": "Spironolactone", "action": "Continue", "reason": "CKD"},
            {"medication": "Zolpidem", "action": "Deprescribe", "reason": "Beers"},
        ],
        "changes": [
            {"action": "stop", "medication": "Simvastatin", "rationale": "Duplicate statin therapy"},
            {"action": "replace", "medication": "Ibuprofen", "rationale": "Bleeding risk"},
        ],
    }


def test_monitoring_care_plan_immediate_actions():
    patient = {
        "age": 71,
        "conditions": ["Type 2 diabetes mellitus with CKD", "Atrial fibrillation"],
        "labs": {"potassium": 5.2, "egfr": 34},
    }
    report = build_monitoring_care_plan(
        patient=patient,
        recommended_regimen=_robert_regimen(),
    )
    text = format_monitoring_care_plan_text(report)
    assert "Stop duplicate statin therapy" in text
    assert "Discontinue ibuprofen" in text
    assert "INR" in text
    assert "Potassium" in text
    assert "Empagliflozin" in text
    assert "Warfarin" in text
    assert "Responsible:" in text
    assert "Anticoagulation Clinic" in text


def test_preventive_care_diabetes_gap_separates_current_and_recommended():
    patient = {
        "age": 71,
        "conditions": ["Type 2 diabetes mellitus with CKD"],
    }
    regimen = {
        "regimen_plan": [
            {"medication": "Metformin", "action": "Continue"},
            {"medication": "Glipizide", "action": "Replace"},
            {"medication": "Empagliflozin", "action": "Add"},
        ],
    }
    report = build_preventive_care_report(
        patient=patient,
        recommended_regimen=regimen,
        guideline_report={
            "findings": [{"recommendation": "Add SGLT2 inhibitor", "reason": "ADA/KDIGO"}],
        },
    )
    text = format_preventive_care_text(report)
    assert "Current Regimen" in text
    assert "Metformin" in text
    assert "Recommended Addition" in text
    assert "Empagliflozin" in text
    assert "Guideline gap will be resolved if recommendation accepted" in text
    diabetes = next(section for section in report["disease_sections"] if section["condition"] == "Diabetes")
    assert "empagliflozin" not in {name.lower() for name in diabetes["current"]}


def test_preventive_care_includes_uspstf_when_cache_available(monkeypatch):
    fixture = json.loads(
        (Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "uspstf" / "prevention_taskforce_sample.json").read_text(
            encoding="utf-8"
        )
    )
    monkeypatch.setattr(
        "backend.services.evidence.uspstf_api.load_cached_payload",
        lambda cache_dir=None: fixture,
    )

    report = build_preventive_care_report(patient={"age": 50, "sex": "female"})
    assert report.get("uspstf_status") == "ready"
    assert report.get("uspstf_recommendations")
    text = format_preventive_care_text(report)
    assert "USPSTF Preventive Recommendations" in text
    assert "Copyright:" in text


def test_preventive_care_uspstf_status_unavailable_without_cache(monkeypatch):
    monkeypatch.setattr(
        "backend.services.evidence.uspstf_api.load_cached_payload",
        lambda cache_dir=None: None,
    )
    report = build_preventive_care_report(patient={"age": 50, "sex": "female"})
    assert report.get("uspstf_status") == "unavailable"
    assert report.get("uspstf_recommendations") is None
    assert report.get("primary_prevention")


def test_preventive_care_uspstf_status_incomplete_without_sex(monkeypatch):
    fixture = json.loads(
        (Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "uspstf" / "prevention_taskforce_sample.json").read_text(
            encoding="utf-8"
        )
    )
    monkeypatch.setattr(
        "backend.services.evidence.uspstf_api.load_cached_payload",
        lambda cache_dir=None: fixture,
    )
    report = build_preventive_care_report(patient={"age": 50})
    assert report.get("uspstf_status") == "incomplete_profile"
    assert report.get("uspstf_recommendations", {}).get("status") == "incomplete_profile"


def test_preventive_care_suppresses_primary_prevention_when_uspstf_ready(monkeypatch):
    fixture = json.loads(
        (Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "uspstf" / "prevention_taskforce_sample.json").read_text(
            encoding="utf-8"
        )
    )
    monkeypatch.setattr(
        "backend.services.evidence.uspstf_api.load_cached_payload",
        lambda cache_dir=None: fixture,
    )
    report = build_preventive_care_report(patient={"age": 50, "sex": "female"})
    assert report.get("uspstf_status") == "ready"
    assert report.get("primary_prevention") == []


def test_preventive_care_diabetes_and_ckd_gaps():
    patient = {
        "age": 71,
        "conditions": [
            "Type 2 diabetes mellitus with CKD",
            "Atrial fibrillation",
            "Hyperlipidemia",
        ],
    }
    regimen = {
        "regimen_plan": [
            {"medication": "Metformin", "action": "Continue"},
            {"medication": "Empagliflozin", "action": "Add"},
            {"medication": "Atorvastatin", "action": "Continue"},
        ],
    }
    report = build_preventive_care_report(
        patient=patient,
        recommended_regimen=regimen,
        guideline_report={
            "findings": [{"recommendation": "Add SGLT2 inhibitor", "reason": "ADA/KDIGO"}],
            "risk_calculators": [
                {
                    "id": "cha2ds2_vasc",
                    "title": "CHA₂DS₂-VASc",
                    "status": "calculated",
                    "values": {"score": 4},
                    "recommendation": "Anticoagulation generally indicated",
                },
            ],
        },
    )
    text = format_preventive_care_text(report)
    assert "Diabetes" in text
    assert "CKD" in text
    assert "Atrial Fibrillation" in text
    assert "Influenza" in text
    assert "Status:" in text
    assert "Recommendation:" in text
    assert "CHA₂DS₂-VASc" in text
