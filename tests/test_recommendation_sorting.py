"""Tests for recommendation workflow ordering."""

from __future__ import annotations

from backend.services.reports.presentation_engine import format_recommendation_registry_master
from backend.services.reports.recommendation_sorting import sort_recommendations_for_workflow


def test_registry_sorts_by_due_date_then_confidence():
    recs = [
        {
            "id": "REC-002",
            "title": "Metformin",
            "priority": "High",
            "due_date": "2026-07-30",
            "confidence": {"percent": 78},
            "action": {"display": "Reduce"},
            "urgency": "Routine",
        },
        {
            "id": "REC-001",
            "title": "Aspirin",
            "priority": "High",
            "due_date": "2026-06-30",
            "confidence": {"percent": 96},
            "action": {"display": "Review"},
            "urgency": "Immediate",
        },
    ]
    ordered = sort_recommendations_for_workflow(recs)
    assert [item["id"] for item in ordered] == ["REC-001", "REC-002"]

    lines = format_recommendation_registry_master({"all_recommendations": ordered, "by_id": {r["id"]: r for r in ordered}})
    text = "\n".join(lines)
    assert text.index("REC-001") < text.index("REC-002")
