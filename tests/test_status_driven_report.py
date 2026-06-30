"""Tests for status-driven reports, monitoring MOS, and patient-specific preventive care."""

from __future__ import annotations

from backend.services.reports.clinical_payload import build_mos_chart_data
from backend.services.reports.monitoring_score import compute_monitoring_score
from backend.services.reports.preventive_care import build_preventive_care_report
from backend.services.reports.recommendation_engine import build_recommendation_registry
from backend.services.reports.recommendation_evolution import evolve_registry_from_status
from backend.services.reports.recommendation_lifecycle import update_recommendation_in_registry
from backend.services.reports.registry_enrichment import enrich_recommendation_registry
from backend.services.reports.action_dashboard import build_action_dashboard


def _spironolactone_regimen():
    return {
        "regimen_plan": [
            {
                "medication": "Spironolactone 25 mg daily",
                "action": "Temporarily Hold",
                "reason": "Serum potassium 5.2",
            },
        ],
        "changes": [
            {"action": "temporarily hold", "medication": "Spironolactone"},
        ],
    }


def test_completed_spironolactone_spawns_restart_recommendation():
    registry = build_recommendation_registry(
        recommended_regimen=_spironolactone_regimen(),
        interaction_catalog={"interactions": []},
    )
    registry = update_recommendation_in_registry(
        registry,
        "REC-001",
        {
            "status": "completed",
            "completed_by": "Dr. Smith",
            "completed_date": "2026-08-12",
            "outcome": "Potassium normalized to 4.6",
        },
    )
    evolved = evolve_registry_from_status(
        registry,
        patient={"labs": {"potassium": 4.6}},
        visit_date="2026-09-15",
    )
    parent = evolved["by_id"]["REC-001"]
    assert parent.get("next_recommendation", {}).get("id")
    assert "Restart spironolactone" in (parent.get("next_recommendation") or {}).get("title", "")
    spawned = [
        rec for rec in evolved["recommendations"]
        if "Restart spironolactone" in (rec.get("title") or "")
    ]
    assert spawned
    assert spawned[0]["status"] == "open"
    assert spawned[0]["evolved_from"] == "REC-001"


def test_action_dashboard_hides_completed_recommendations():
    registry = build_recommendation_registry(
        recommended_regimen=_spironolactone_regimen(),
        interaction_catalog={"interactions": []},
    )
    registry = update_recommendation_in_registry(
        registry,
        "REC-001",
        {"status": "completed", "outcome": "Potassium normalized"},
    )
    dashboard = build_action_dashboard(
        _spironolactone_regimen(),
        recommendation_registry=registry,
    )
    meds = [
        item.get("medication")
        for group in dashboard.get("urgency_groups") or []
        for bucket in (group.get("actions") or {}).values()
        for item in bucket
    ]
    assert not any("Spironolactone" in (med or "") for med in meds)


def test_monitoring_score_reflects_open_tasks_and_hyperkalemia():
    registry = enrich_recommendation_registry(
        build_recommendation_registry(
            recommended_regimen={
                "regimen_plan": [{"medication": "Ibuprofen", "action": "Replace"}],
                "changes": [{"action": "replace", "medication": "Ibuprofen"}],
            },
            interaction_catalog={"interactions": []},
        ),
        medication_sections=[],
        interaction_catalog={"interactions": []},
    )
    burden = compute_monitoring_score(
        registry,
        patient={"labs": {"potassium": 5.2}},
    )
    assert burden["score"] < 100
    assert burden["issues"]

    mos = build_mos_chart_data(
        {"overall_score": 50, "component_scores": {"safety": 40, "cost": 80, "pill_burden": 60}},
        recommendation_registry=registry,
        patient={"labs": {"potassium": 5.2}},
    )
    assert mos["components"]["Monitoring"] < 10
    assert mos["monitoring_burden"]["open_monitoring_count"] >= 1


def test_preventive_care_suppresses_documented_items():
    patient = {
        "age": 71,
        "conditions": ["Type 2 diabetes mellitus with CKD", "Hypertension"],
        "preventive_care": {
            "immunizations": [
                {"id": "influenza_vaccine", "date": "2026-01-15"},
                {"id": "pcv20", "date": "2024-06-01"},
            ],
            "screenings": [
                {"id": "diabetic_eye_exam", "date": "2025-12-01"},
            ],
            "labs": [
                {"id": "urine_albumin", "date": "2026-05-15"},
            ],
        },
    }
    report = build_preventive_care_report(
        patient=patient,
        medications=[],
        recommended_regimen={"regimen_plan": []},
        visit_date="2026-06-29",
    )
    due_labels = {item["label"] for item in report.get("preventive_screening") or []}
    assert "Influenza vaccine" not in due_labels
    assert "PCV20 (pneumococcal)" not in due_labels
    assert "Diabetic eye exam" not in due_labels
    assert "Urine albumin" not in due_labels
    completed = report.get("completed_preventive_care") or []
    assert any(item["id"] == "influenza_vaccine" for item in completed)
    ckd = next(sec for sec in report["disease_sections"] if sec.get("condition") == "CKD")
    assert "documented" in (ckd.get("status") or "").lower()
