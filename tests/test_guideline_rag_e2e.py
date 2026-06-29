"""End-to-end guideline RAG via check_guideline_adherence."""

from unittest.mock import patch

from backend.services.optimization.guidelines import check_guideline_adherence


def _meds():
    return [
        {
            "raw_name": "lisinopril 10mg",
            "generic_name": "lisinopril",
            "status": "found",
            "related": {"IN": ["lisinopril"]},
        },
        {
            "raw_name": "metoprolol 25mg",
            "generic_name": "metoprolol",
            "status": "found",
            "related": {"IN": ["metoprolol"]},
        },
    ]


def _mock_rag_result():
    return {
        "routing_mode": "condition_routed",
        "active_route_count": 1,
        "routes": [{
            "route_id": "heart_failure",
            "matched_condition": "Heart failure",
            "display_name": "Heart failure",
            "society": "ACC/AHA",
            "guideline_title": "2022 AHA/ACC/HFSA Heart Failure Guideline",
            "query": "heart failure GDMT lisinopril metoprolol",
            "status": "retrieved",
            "evidence_count": 1,
            "evidence": [{
                "source_url": "https://www.heart.org/en/health-topics/heart-failure",
                "document_title": "AHA Heart Failure Overview",
                "text": "Guideline-directed medical therapy is recommended for heart failure.",
                "similarity": 0.78,
                "recommendation_hint": "Guideline-directed medical therapy is recommended for heart failure.",
                "excerpt_display": "Guideline-directed medical therapy is recommended for heart failure.",
            }],
        }],
        "guideline_evidence": [{
            "route_id": "heart_failure",
            "matched_condition": "Heart failure",
            "society": "ACC/AHA",
            "guideline_title": "2022 AHA/ACC/HFSA Heart Failure Guideline",
            "source_url": "https://www.heart.org/en/health-topics/heart-failure",
            "document_title": "AHA Heart Failure Overview",
            "text": "Guideline-directed medical therapy is recommended for heart failure.",
            "similarity": 0.78,
            "recommendation_hint": "Guideline-directed medical therapy is recommended for heart failure.",
            "excerpt_display": "Guideline-directed medical therapy is recommended for heart failure.",
        }],
    }


@patch("backend.services.optimization.guidelines.retrieve_for_patient")
def test_check_guideline_adherence_retrieves_routed_evidence(mock_retrieve):
    mock_retrieve.return_value = _mock_rag_result()
    result = check_guideline_adherence(
        _meds(),
        {"conditions": ["Heart Failure", "Type 2 Diabetes"], "age": 65},
    )
    evidence = result.get("guideline_evidence") or []
    assert result.get("rag_routing_mode") == "condition_routed"
    assert result.get("guideline_routes")
    assert evidence
    assert evidence[0]["route_id"] == "heart_failure"
    assert result["guideline_recommendations"]["recommendation_count"] >= 1


@patch("backend.services.optimization.guidelines.retrieve_for_patient")
def test_check_guideline_adherence_builds_structured_recommendations(mock_retrieve):
    mock_retrieve.return_value = {
        "routing_mode": "condition_routed",
        "active_route_count": 1,
        "routes": [{
            "route_id": "atrial_fibrillation",
            "matched_condition": "Atrial fibrillation",
            "display_name": "Atrial fibrillation",
            "society": "ACC/AHA",
            "guideline_title": "2023 ACC/AHA/ACCP/HRS Guideline for AF",
            "status": "retrieved",
            "evidence_count": 1,
            "evidence": [{
                "source_url": "https://www.heart.org/en/health-topics/atrial-fibrillation/treatment",
                "document_title": "AHA Atrial Fibrillation Treatment Overview",
                "text": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
                "similarity": 0.81,
                "recommendation_hint": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
                "excerpt_display": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
            }],
        }],
        "guideline_evidence": [{
            "route_id": "atrial_fibrillation",
            "source_url": "https://www.heart.org/en/health-topics/atrial-fibrillation/treatment",
            "document_title": "AHA Atrial Fibrillation Treatment Overview",
            "text": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
            "similarity": 0.81,
            "recommendation_hint": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
            "excerpt_display": "Oral anticoagulation is recommended for stroke prevention in atrial fibrillation.",
        }],
    }
    result = check_guideline_adherence(
        _meds(),
        {"conditions": ["Atrial fibrillation"], "age": 76, "sex": "female"},
    )
    recs = (result.get("guideline_recommendations") or {}).get("recommendations") or []
    assert result.get("rag_routing_mode") == "condition_routed"
    assert recs
    assert any("anticoagulation" in item["recommendation"].lower() for item in recs)
