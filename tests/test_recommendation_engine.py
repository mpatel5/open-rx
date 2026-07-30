"""Tests for recommendation registry and clinical payload."""

from __future__ import annotations

from backend.services.reports.clinical_payload import build_clinical_payload
from backend.services.reports.recommendation_engine import build_recommendation_registry


def test_recommendation_registry_assigns_ids_and_dependencies():
    registry = build_recommendation_registry(
        recommended_regimen={
            "regimen_plan": [
                {"medication": "Ibuprofen", "action": "Replace", "reason": "Bleeding risk with anticoagulation"},
                {"medication": "Warfarin", "action": "Continue"},
            ],
            "changes": [
                {"action": "replace", "medication": "Ibuprofen", "rationale": "Bleeding risk with anticoagulation"},
            ],
        },
        interaction_catalog={
            "interactions": [{
                "drug_a": "ibuprofen",
                "drug_b": "warfarin",
                "recommendation_confidence": {"percent": 96, "label": "Very High", "clinical_urgency": "Immediate"},
            }],
        },
    )
    recs = registry["recommendations"]
    assert recs[0]["id"] == "REC-001"
    assert recs[0]["action"]["verb"] == "STOP"
    assert recs[0]["priority"] in {"Critical", "High"}
    assert recs[0]["expected_benefit"]
    assert recs[0]["risk_if_ignored"]
    assert recs[0]["history"][0]["state"] == "current"

    monitoring = [item for item in recs if item["type"] == "monitoring"]
    assert monitoring
    inr = next(item for item in monitoring if "INR" in item["title"])
    assert inr["depends_on"] == ["REC-001"]
    assert registry["by_id"]["REC-001"]["enables"]


def test_clinical_payload_structure():
    payload = build_clinical_payload(
        patient={"age": 72, "conditions": ["CKD stage 3", "Atrial fibrillation"]},
        medications=[{"raw_name": "Warfarin 5 mg", "generic_name": "warfarin"}],
        recommended_regimen={
            "regimen_plan": [
                {"medication": "Simvastatin", "action": "Stop", "reason": "Duplicate statin therapy"},
            ],
            "changes": [
                {"action": "stop", "medication": "Simvastatin", "rationale": "Duplicate statin therapy"},
            ],
            "global_reasoning_graph": {
                "branches": [{"hub": "Anticoagulation", "paths": [["Ibuprofen", "Bleeding risk"]]}],
                "graph": "Patient",
            },
        },
        optimization_report={
            "overall_score": 69,
            "component_scores": {"safety": 43, "cost": 48, "pill_burden": 40},
            "safety_details": {"guideline_gaps": 2, "renal_dosing_issues": 1},
        },
    )
    assert "patient" in payload
    assert "recommendations" in payload
    assert payload["recommendations"][0]["id"].startswith("REC-")
    assert "day0" in payload["timeline"]
    assert "week1" in payload["timeline"]
    assert "month3" in payload["timeline"]
    assert payload["knowledge_graph"]["nodes"]
    assert payload["knowledge_graph"]["edges"]
    assert payload["mos"]["score"] == 69
    assert "Safety" in payload["mos"]["components"]
    assert payload["medications"][0]["generic"] == "warfarin"
