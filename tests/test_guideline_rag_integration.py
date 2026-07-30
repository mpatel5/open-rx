"""Guideline optimizer findings with retrieved RAG evidence."""

from backend.services.findings.emitter import evidence_from_rag
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules


def test_optimizer_finding_uses_retrieved_rag_evidence():
    recommendation_ref = {
        "recommendation_id": "heart_failure_hf_gdmt",
        "route_id": "heart_failure",
        "topic_id": "hf_gdmt",
        "condition": "Heart failure (HFrEF)",
        "guideline": {"society": "AHA/ACC/HFSA", "title": "2022 Heart Failure Guideline"},
        "evidence": {
            "source_url": "https://www.heart.org/en/health-topics/heart-failure/treatment-options-for-heart-failure",
            "document_title": "AHA Heart Failure Treatment Options",
            "excerpt_display": "SGLT2 inhibitors are recommended as foundational therapy for HFrEF.",
            "recommendation_hint": "SGLT2 inhibitors are recommended as foundational therapy for HFrEF.",
            "similarity": 0.81,
        },
    }
    rag_evidence = evidence_from_rag(recommendation_ref["evidence"], source_label="AHA/ACC/HFSA")
    assert rag_evidence
    assert rag_evidence[0].source_type == "retrieved"
    assert rag_evidence[0].reference_url.startswith("https://")

    hf_meds = [
        {
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 20 mg daily",
            "status": "found",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "generic_name": "metoprolol",
            "raw_name": "Metoprolol 100 mg daily",
            "status": "found",
            "related": {"IN": ["metoprolol"]},
            "related_concepts": ["Beta-Adrenergic Blocker"],
        },
        {
            "generic_name": "furosemide",
            "raw_name": "Furosemide 40 mg daily",
            "status": "found",
            "related": {"IN": ["furosemide"]},
        },
    ]

    findings = evaluate_guideline_optimizer_rules(
        hf_meds,
        {"age": 76, "sex": "female", "conditions": ["Heart failure (HFrEF)"], "labs": {"egfr": 42}},
        conditions=["Heart failure (HFrEF)"],
        active_route_ids={"heart_failure"},
        guideline_recommendations={"recommendations": [recommendation_ref]},
        guideline_routes=[{
            "route_id": "heart_failure",
            "evidence_count": 2,
            "evidence": [
                recommendation_ref["evidence"],
                {
                    "source_url": "https://example.org/hf-secondary",
                    "similarity": 0.74,
                    "excerpt_display": "ACE inhibitors and beta blockers remain core GDMT in HFrEF.",
                },
            ],
        }],
        guideline_evidence=[
            recommendation_ref["evidence"],
            {
                "route_id": "heart_failure",
                "source_url": "https://example.org/hf-secondary",
                "similarity": 0.74,
            },
        ],
    )
    assert findings
    hf_finding = next(item for item in findings if item["rule_id"] == "hf_missing_sglt2i")
    evidence = hf_finding.get("evidence") or []
    assert isinstance(evidence, list)
    assert evidence[0]["source_type"] == "retrieved"
    assert hf_finding.get("audit")
    retrieval = hf_finding["audit"].get("retrieval") or {}
    assert retrieval.get("route") == "heart_failure"
    assert retrieval.get("retriever") == "sqlite_embedding"
    assert retrieval.get("chunks_retrieved") >= 2
    assert retrieval.get("similarity_scores") == [0.81]
