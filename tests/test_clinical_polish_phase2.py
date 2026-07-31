"""Tests for clinical polish phase 2: SDM, score explanation, interaction quality."""

from __future__ import annotations

from backend.services.reports.expected_clinical_outcomes import build_expected_clinical_outcomes
from backend.services.reports.shared_decision_making import build_shared_decision_making_report
from backend.services.clinical.interaction_detection import detect_interactions


def test_omeprazole_simvastatin_not_forced_by_curated_catalog():
    """CYP3A4 class false-positive: must not invent a finding without label evidence."""
    medications = [
        {
            "status": "found",
            "raw_name": "Omeprazole",
            "generic_name": "omeprazole",
            "related": {"IN": ["omeprazole"]},
            "related_concepts": ["Proton Pump Inhibitor", "Cytochrome P450 3A4 Inhibitors"],
        },
        {
            "status": "found",
            "raw_name": "Simvastatin",
            "generic_name": "simvastatin",
            "related": {"IN": ["simvastatin"]},
            "related_concepts": ["HMG-CoA Reductase Inhibitors"],
        },
    ]
    result = detect_interactions(medications)
    assert not any(item.get("curated_pair_id") for item in result["interactions"])
    for item in result["interactions"]:
        blob = " ".join(
            [
                str(item.get("source") or ""),
                str((item.get("evidence_metadata") or {}).get("source") or ""),
            ]
        ).lower()
        assert "pharmacist" not in blob
        assert "lexicomp" not in blob


def test_shared_decision_making_includes_glipizide_switch():
    report = build_shared_decision_making_report({
        "changes": [{
            "action": "switch",
            "medication": "Glipizide",
            "replacement": "Empagliflozin",
            "rationale": "Guideline-preferred agent for diabetic kidney disease",
        }],
    })
    assert report["recommendations"]
    item = report["recommendations"][0]
    assert "Glipizide" in item["title"]
    from backend.services.reports.evidence_provenance import confidence_label_from_percent

    assert "Less hypoglycemia" in item["benefits"]
    confidence = item["recommendation_confidence"]
    assert confidence["percent"] is not None
    assert confidence["label"] == confidence_label_from_percent(confidence["percent"])


def test_expected_outcomes_include_score_explanation():
    report = build_expected_clinical_outcomes(
        {
            "current": {
                "overall_score": 26,
                "component_scores": {"safety": 10, "cost": 85, "pill_burden": 0},
                "interaction_count": 5,
            },
            "projected": {
                "overall_score": 69,
                "component_scores": {"safety": 84, "cost": 90, "pill_burden": 20},
                "interaction_count": 2,
            },
        },
        recommended_regimen={
            "changes": [{"action": "stop", "medication": "Simvastatin", "rationale": "Duplicate statin therapy"}],
            "regimen_plan": [
                {"medication": "Ibuprofen", "action": "Replace"},
                {"medication": "Glipizide", "action": "Replace"},
            ],
        },
    )
    assert report["score_explanation"]["components"]
    assert any(item["label"] == "Safety" for item in report["score_explanation"]["components"])
    assert report["outcomes"][0]["evidence_strength"].startswith("★")
