"""Tests for condition-routed guideline RAG."""

from unittest.mock import patch

from backend.services.evidence.condition_router import (
    metadata_matches_route,
    resolve_active_routes,
)
from backend.services.evidence.guidelines_retriever import retrieve_for_patient


def test_resolve_active_routes_for_af_and_hf():
    conditions = [
        "Atrial fibrillation (persistent)",
        "Heart failure with reduced ejection fraction",
    ]
    routes = resolve_active_routes(conditions, patient={"age": 76})
    route_ids = {route["route_id"] for route in routes}
    assert "atrial_fibrillation" in route_ids
    assert "heart_failure" in route_ids


def test_diabetes_ckd_route_requires_both_diabetes_and_ckd_context():
    diabetes_only = resolve_active_routes(["Type 2 diabetes mellitus"], patient={"age": 65})
    assert "diabetes_ckd" not in {route["route_id"] for route in diabetes_only}
    assert "diabetes" in {route["route_id"] for route in diabetes_only}

    combined = resolve_active_routes(
        ["Type 2 diabetes mellitus", "Chronic kidney disease stage 3"],
        patient={"age": 65, "labs": {"egfr": 42}},
    )
    route_ids = {route["route_id"] for route in combined}
    assert "diabetes_ckd" in route_ids
    assert "diabetes" not in route_ids


def test_diabetes_ckd_can_trigger_from_low_egfr_without_ckd_condition():
    routes = resolve_active_routes(
        ["Type 2 diabetes mellitus"],
        patient={"labs": {"egfr": 42}},
    )
    assert "diabetes_ckd" in {route["route_id"] for route in routes}


def test_metadata_matches_route_by_guideline_id():
    route = {
        "indexed_sources": [{"guideline_id": "acc_aha_af_2023"}],
    }
    assert metadata_matches_route(
        {"guideline_id": "acc_aha_af_2023", "source_url": "", "document_title": ""},
        route,
    )
    assert not metadata_matches_route(
        {"guideline_id": "gold_copd", "source_url": "", "document_title": ""},
        route,
    )


@patch("backend.services.evidence.guidelines_retriever.retrieve_guidelines")
def test_retrieve_for_patient_returns_condition_routed_structure(mock_retrieve):
    mock_retrieve.return_value = [{
        "source_url": "https://www.heart.org/en/health-topics/atrial-fibrillation/treatment",
        "document_title": "AHA Atrial Fibrillation Treatment Overview",
        "category": "Cardiology",
        "guideline_id": "acc_aha_af_2023",
        "text": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
        "similarity": 0.81,
        "recommendation_hint": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
        "excerpt_display": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
    }]

    result = retrieve_for_patient(
        medications=[{
            "status": "found",
            "generic_name": "warfarin",
            "raw_name": "Warfarin 5 mg",
            "related": {"IN": ["warfarin"]},
        }],
        conditions=["Atrial fibrillation (persistent)"],
        patient={"age": 76, "labs": {"inr": 3.2}},
    )

    assert result["routing_mode"] == "condition_routed"
    assert result["active_route_count"] == 1
    assert result["routes"][0]["route_id"] == "atrial_fibrillation"
    assert result["routes"][0]["society"] == "ACC/AHA"
    assert result["guideline_evidence"][0]["route_id"] == "atrial_fibrillation"
    assert mock_retrieve.called
    query = mock_retrieve.call_args[0][0]
    assert "anticoagulation" in query.lower()


@patch("backend.services.evidence.guidelines_retriever.retrieve_guidelines")
def test_retrieve_for_patient_marks_missing_index_as_source_not_indexed(mock_retrieve):
    mock_retrieve.return_value = []
    result = retrieve_for_patient(
        medications=[{"status": "found", "generic_name": "albuterol", "related": {"IN": ["albuterol"]}}],
        conditions=["Asthma"],
        patient={"age": 40},
    )
    assert result["routes"][0]["route_id"] == "asthma"
    assert result["routes"][0]["status"] == "source_not_indexed"
