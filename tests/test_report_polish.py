"""Tests for interaction catalog REC linkage and patient report dedupe."""

from __future__ import annotations

from backend.services.reports.interaction_registry import (
    _actionable_rec_ids_for_pair,
    format_interaction_catalog_text,
)
from backend.services.reports.patient_report import _message_theme, build_patient_report
from backend.services.reports.recommendation_engine import build_recommendation_registry


def test_interaction_catalog_skips_medication_status():
    registry = build_recommendation_registry(
        recommended_regimen={
            "regimen_plan": [
                {"medication": "Omeprazole 20 mg daily", "action": "Continue"},
                {"medication": "Warfarin 5 mg daily", "action": "Continue"},
            ],
            "changes": [],
        },
    )
    assert len(registry.get("medication_status") or []) == 2
    assert not registry["recommendations"]
    actionable = _actionable_rec_ids_for_pair(registry, "omeprazole", "warfarin")
    assert not actionable

    text = "\n".join(format_interaction_catalog_text(
        {
            "interactions": [{
                "pair_label": "Omeprazole + Warfarin",
                "drug_a": "omeprazole",
                "drug_b": "warfarin",
                "severity_group": "Moderate",
                "recommendation_confidence": {"percent": 83},
            }],
        },
        recommendation_registry=registry,
    ))
    assert "REC-015" not in text
    assert "Review interaction (no regimen change recommended)" in text
    assert "83% (High)" in text


def test_patient_report_dedupes_bleeding_messages():
    report = build_patient_report(
        executive_summary={
            "top_priorities": [
                {"action": "Stop ibuprofen", "medication": "Ibuprofen"},
                {"action": "Monitor INR with warfarin and omeprazole", "medication": "Warfarin"},
            ],
        },
    )
    bleeding = [msg for msg in report["key_messages"] if _message_theme(msg) == "bleeding_risk"]
    assert len(bleeding) == 1
    assert "pain medicine" in bleeding[0].lower() or "blood thinner" in bleeding[0].lower()
