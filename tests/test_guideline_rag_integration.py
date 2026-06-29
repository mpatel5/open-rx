"""Guideline optimizer findings with retrieved RAG evidence."""

from backend.services.findings.emitter import evidence_from_rag
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules


def test_optimizer_finding_uses_retrieved_rag_evidence():
    recommendation_ref = {
        "recommendation_id": "atrial_fibrillation_oral_anticoagulation",
        "route_id": "atrial_fibrillation",
        "topic_id": "oral_anticoagulation",
        "condition": "Atrial fibrillation",
        "guideline": {"society": "ACC/AHA", "title": "AF Guideline"},
        "evidence": {
            "source_url": "https://www.heart.org/en/health-topics/atrial-fibrillation/treatment",
            "document_title": "AHA Atrial Fibrillation Treatment Overview",
            "excerpt_display": "Oral anticoagulation is recommended for stroke prevention.",
            "recommendation_hint": "Oral anticoagulation is recommended for stroke prevention.",
            "similarity": 0.81,
        },
    }
    rag_evidence = evidence_from_rag(recommendation_ref["evidence"], source_label="ACC/AHA")
    assert rag_evidence
    assert rag_evidence[0].source_type == "retrieved"
    assert rag_evidence[0].reference_url.startswith("https://")

    findings = evaluate_guideline_optimizer_rules(
        [{
            "generic_name": "warfarin",
            "raw_name": "Warfarin 5 mg daily",
            "status": "found",
        }],
        {"age": 76, "sex": "female", "conditions": ["Atrial fibrillation"]},
        conditions=["Atrial fibrillation"],
        active_route_ids={"atrial_fibrillation"},
        risk_calculators={"cha2ds2_vasc": {"score": 5}},
        guideline_recommendations={"recommendations": [recommendation_ref]},
        guideline_routes=[{
            "route_id": "atrial_fibrillation",
            "evidence_count": 2,
            "evidence": [
                recommendation_ref["evidence"],
                {
                    "source_url": "https://example.org/af-secondary",
                    "similarity": 0.74,
                    "excerpt_display": "Rate control may be appropriate when rhythm control is not selected.",
                },
            ],
        }],
        guideline_evidence=[
            recommendation_ref["evidence"],
            {
                "route_id": "atrial_fibrillation",
                "source_url": "https://example.org/af-secondary",
                "similarity": 0.74,
            },
        ],
    )
    assert findings
    evidence = findings[0].get("evidence") or []
    assert isinstance(evidence, list)
    assert evidence[0]["source_type"] == "retrieved"
    assert findings[0].get("audit")
    retrieval = findings[0]["audit"].get("retrieval") or {}
    assert retrieval.get("route") == "atrial_fibrillation"
    assert retrieval.get("retriever") == "sqlite_embedding"
    assert retrieval.get("chunks_retrieved") >= 2
    assert retrieval.get("similarity_scores") == [0.81]
