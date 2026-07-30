"""Tests for unified medication disposition and optimization review."""

from __future__ import annotations

from backend.services.reports.medication_disposition import (
    attach_medication_dispositions,
    build_medication_dispositions,
    build_optimization_review,
    disposition_display,
)
from backend.services.reports.presentation_engine import format_medication_analysis
from backend.services.reports.recommendation_engine import build_recommendation_registry
from backend.services.reports.registry_enrichment import enrich_recommendation_registry


def _sample_regimen():
    return {
        "regimen_plan": [
            {"medication": "Warfarin 5 mg daily", "action": "Continue", "reason": "AF stroke prevention"},
            {"medication": "Aspirin 81 mg daily", "action": "Review", "reason": "Bleeding risk with warfarin"},
            {"medication": "Metformin 1000 mg BID", "action": "Reduce", "reason": "eGFR 42"},
            {"medication": "Ibuprofen 400 mg PRN", "action": "Stop", "reason": "NSAID with anticoagulation"},
            {"medication": "Empagliflozin 10 mg daily", "action": "Add", "reason": "CKD and HF benefit"},
        ],
        "changes": [
            {"action": "review", "medication": "Aspirin"},
            {"action": "reduce", "medication": "Metformin"},
            {"action": "stop", "medication": "Ibuprofen"},
            {"action": "add", "medication": "Empagliflozin"},
        ],
    }


def test_one_disposition_per_medication():
    registry = build_recommendation_registry(
        recommended_regimen=_sample_regimen(),
        interaction_catalog={"interactions": []},
        visit_date="2026-06-29",
    )
    registry = enrich_recommendation_registry(
        registry,
        recommended_regimen=_sample_regimen(),
        medication_sections=[],
    )
    dispositions = registry.get("medication_dispositions") or []
    assert len(dispositions) == 5
    by_med = {item["medication_token"]: item["disposition"] for item in dispositions}
    assert by_med["warfarin"] == "Continue"
    assert by_med["aspirin"] == "Review"
    assert by_med["metformin"] == "Reduce"
    assert by_med["ibuprofen"] == "Stop"
    assert by_med["empagliflozin"] == "Add"


def test_continue_meds_include_optimization_review():
    row = {"medication": "Warfarin 5 mg daily", "reason": "AF stroke prevention"}
    status_entry = {"monitoring": ["INR every 4 weeks per anticoagulation protocol"]}
    review = build_optimization_review(row, status_entry=status_entry)
    assert "Appropriate therapy" in review["checks"]
    assert "Dose appropriate" in review["checks"]
    assert "Guideline supported" in review["checks"]
    assert any("INR" in line for line in review["monitoring"])
    assert "No contraindications" not in review["checks"]

    registry = build_recommendation_registry(
        recommended_regimen=_sample_regimen(),
        visit_date="2026-06-29",
    )
    attach_medication_dispositions(registry, recommended_regimen=_sample_regimen())
    warfarin = next(item for item in registry["medication_dispositions"] if item["medication_token"] == "warfarin")
    assert warfarin["optimization_review"]["checks"]
    assert warfarin["disposition"] == "Continue"


def test_disposition_icons():
    assert disposition_display("Stop").startswith("🟥")
    assert disposition_display("Continue").startswith("🟩")
    assert disposition_display("Add").startswith("➕")


def test_medication_analysis_shows_disposition_table_and_optimization_review():
    regimen = _sample_regimen()
    registry = enrich_recommendation_registry(
        build_recommendation_registry(recommended_regimen=regimen, visit_date="2026-06-29"),
        recommended_regimen=regimen,
        medication_sections=[],
    )
    lines = format_medication_analysis([], registry, recommended_regimen=regimen)
    text = "\n".join(lines)
    assert "Final disposition" in text
    assert "🟩 Continue" in text
    assert "Optimization review" in text
    assert "✓ Appropriate therapy" in text
    assert "Monitoring" in text
    assert "Medication Status" not in text
