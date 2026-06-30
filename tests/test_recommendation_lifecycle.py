"""Tests for recommendation lifecycle and visit carry-forward."""

from __future__ import annotations

from backend.services.reports.recommendation_engine import build_recommendation_registry
from backend.services.reports.recommendation_lifecycle import build_task_management, update_recommendation_in_registry
from backend.services.reports.registry_enrichment import enrich_recommendation_registry


def _ibuprofen_regimen():
    return {
        "regimen_plan": [{"medication": "Ibuprofen", "action": "Replace"}],
        "changes": [{"action": "replace", "medication": "Ibuprofen"}],
    }


def test_recommendation_has_lifecycle_fields():
    registry = build_recommendation_registry(
        recommended_regimen=_ibuprofen_regimen(),
        interaction_catalog={"interactions": []},
        visit_date="2026-06-29",
    )
    rec = registry["by_id"]["REC-001"]
    assert rec["status"] == "open"
    assert rec["assigned_to"]
    assert rec["created_date"] == "2026-06-29"
    assert rec["due_date"]
    assert "follow_up_tasks" in rec
    assert rec["outcome"] is None


def test_complete_recommendation_moves_to_completed_bucket():
    registry = build_recommendation_registry(
        recommended_regimen=_ibuprofen_regimen(),
        interaction_catalog={"interactions": []},
    )
    updated = update_recommendation_in_registry(
        registry,
        "REC-001",
        {
            "status": "completed",
            "completed_by": "Dr. Smith",
            "completed_date": "2026-08-12",
            "outcome": "Bleeding risk reduced",
        },
    )
    tasks = updated["task_management"]
    completed_ids = {item["id"] for item in tasks["completed"]}
    assert "REC-001" in completed_ids
    assert tasks["completed"][0]["completed_by"] == "Dr. Smith"
    assert tasks["completed"][0]["outcome"] == "Bleeding risk reduced"


def test_merge_prior_registry_keeps_completed_status_on_follow_up():
    visit1 = build_recommendation_registry(
        recommended_regimen=_ibuprofen_regimen(),
        interaction_catalog={"interactions": []},
        visit_date="2026-06-29",
    )
    visit1 = update_recommendation_in_registry(
        visit1,
        "REC-001",
        {
            "status": "completed",
            "completed_by": "Dr. Smith",
            "completed_date": "2026-08-12",
            "outcome": "Bleeding risk reduced",
        },
    )

    visit2 = enrich_recommendation_registry(
        build_recommendation_registry(
            recommended_regimen=_ibuprofen_regimen(),
            interaction_catalog={"interactions": []},
            prior_registry=visit1,
            visit_date="2026-09-15",
        ),
        medication_sections=[],
        interaction_catalog={"interactions": []},
    )

    rec = visit2["by_id"]["REC-001"]
    assert rec["status"] == "completed"
    assert rec["completed_by"] == "Dr. Smith"
    assert rec["outcome"] == "Bleeding risk reduced"
    completed_ids = {item["id"] for item in visit2["task_management"]["completed"]}
    assert "REC-001" in completed_ids


def test_medication_status_without_rec_ids():
    registry = build_recommendation_registry(
        recommended_regimen={
            "regimen_plan": [
                {"medication": "Warfarin 5 mg daily", "action": "Continue", "reason": "AF stroke prevention"},
                {"medication": "Atorvastatin 80 mg daily", "action": "Continue"},
            ],
            "changes": [],
        },
        visit_date="2026-06-29",
    )
    status_entries = registry.get("medication_status") or []
    assert len(status_entries) == 2
    assert not any(rec.get("type") == "continue_therapy" for rec in registry["recommendations"])
    warfarin = next(item for item in status_entries if item["medication_token"] == "warfarin")
    assert warfarin["status"] == "Continue"
    assert "AF" in warfarin["reason"] or "stroke" in warfarin["reason"].lower()
    assert warfarin.get("last_reviewed") == "2026-06-29"
    assert "warfarin" not in (registry.get("by_medication") or {})

    tasks = build_task_management(registry)
    assert not any("Warfarin" in (item.get("title") or "") for bucket in tasks.values() for item in bucket)
