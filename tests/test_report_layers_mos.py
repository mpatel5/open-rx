"""Tests for layered report structure and MOS™ product surface."""

from __future__ import annotations

from backend.services.reports.clinical_payload import build_clinical_payload
from backend.services.reports.formatter import format_prescriber_report
from backend.services.reports.mos_product import build_mos_trend, enrich_mos_payload, format_mos_hero
from backend.services.reports.report_layers import build_report_layers


def test_report_layers_reference_canonical_recommendations():
    registry = {
        "all_recommendations": [
            {"id": "REC-001", "status": "open", "priority": "High", "title": "Stop ibuprofen"},
            {"id": "REC-002", "status": "completed", "priority": "Medium", "title": "Reduce metformin"},
        ],
        "by_id": {
            "REC-001": {"id": "REC-001", "status": "open"},
            "REC-002": {"id": "REC-002", "status": "completed"},
        },
        "medication_dispositions": [
            {"medication_token": "ibuprofen", "recommendation_id": "REC-001"},
            {"medication_token": "warfarin", "disposition": "Continue"},
        ],
    }
    payload = {"medication_dispositions": registry["medication_dispositions"]}
    layers = build_report_layers(registry=registry, clinical_payload=payload)
    assert layers["canonical_recommendations"] == "clinical_payload.recommendation_index"
    action_layer = next(layer for layer in layers["layers"] if layer["id"] == "action_items")
    assert action_layer["refs"]["recommendation_ids"] == ["REC-001"]
    assert action_layer["refs"]["canonical_source"] == "clinical_payload.recommendation_index"


def test_summary_view_is_shorter_than_full_report():
    pipeline = {
        "patient": {"age": 71, "conditions": ["Diabetes", "CKD"]},
        "executive_summary": {
            "optimization_score": 48,
            "optimization_score_display": "48 / 100",
            "optimization_score_title": "Medication Optimization Score",
        },
        "clinical_payload": {
            "mos": enrich_mos_payload({"score": 48, "components": {"Safety": 20, "Cost": 10}}),
        },
        "medication_optimization_plan": {"medications": [{"medication": "Metformin", "display_name": "Metformin"}]},
        "recommendation_registry": {
            "all_recommendations": [{"id": "REC-001", "status": "open", "priority": "High", "title": "Reduce metformin"}],
            "by_id": {"REC-001": {"id": "REC-001", "status": "open", "priority": "High", "title": "Reduce metformin"}},
            "medication_dispositions": [],
        },
        "action_dashboard": {"urgency_groups": []},
        "recommended_regimen": {"regimen_plan": [{"medication": "Metformin", "action": "Continue"}]},
        "interaction_catalog": {"interactions": [{"pair": "a"}]},
        "optimization_report": {"overall_score": 48},
    }
    summary_text = format_prescriber_report(pipeline, detail_level="summary")
    full_text = format_prescriber_report(pipeline, detail_level="full")
    assert len(summary_text.splitlines()) < len(full_text.splitlines())
    assert "EXECUTIVE SUMMARY" in summary_text
    assert "MEDICATION REVIEW" in summary_text
    assert "ACTION ITEMS" in summary_text
    assert "APPENDIX" not in summary_text
    assert "EVIDENCE" not in summary_text
    assert "MOS™" in summary_text
    assert "recommendation_index" in summary_text


def test_mos_trend_renders_longitudinal_series():
    mos = enrich_mos_payload(
        {"score": 84, "components": {"Safety": 35, "Guidelines": 10, "Monitoring": 8, "Cost": 12, "PillBurden": 9}},
        patient={
            "mos_history": [
                {"visit": 1, "score": 26, "visit_date": "2026-01-15"},
                {"visit": 2, "score": 48, "visit_date": "2026-03-20"},
                {"visit": 3, "score": 71, "visit_date": "2026-05-10"},
            ],
        },
        visit_date="2026-06-30",
    )
    text = "\n".join(format_mos_hero(mos))
    assert "MOS™" in text
    assert "Trend" in text
    assert "26" in text
    assert "84" in text
    assert "← current" in text
    trend = build_mos_trend(84, patient={"mos_history": [{"visit": 1, "score": 26}]}, visit_date="2026-06-30")
    assert len(trend) == 2
    assert trend[-1]["current"] is True


def test_clinical_payload_includes_report_layers():
    payload = build_clinical_payload(
        patient={"age": 70},
        medications=[{"generic_name": "metformin", "raw_name": "Metformin"}],
        recommended_regimen={"regimen_plan": [{"medication": "Metformin", "action": "Continue"}]},
        optimization_report={"overall_score": 55, "component_scores": {"safety": 60, "cost": 50, "pill_burden": 40}},
    )
    assert payload["mos"]["brand"] == "MOS™"
    assert payload["report_layers"]["canonical_recommendations"] == "clinical_payload.recommendation_index"
