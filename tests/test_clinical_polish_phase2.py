"""Tests for clinical polish phase 2: SDM, score explanation, interaction quality."""

from __future__ import annotations

from backend.services.reports.expected_clinical_outcomes import build_expected_clinical_outcomes
from backend.services.reports.shared_decision_making import build_shared_decision_making_report
from backend.services.safety.class_overview_interaction_loader import load_class_overview_interaction_pairs
from backend.services.safety.curated_interactions import find_curated_pair


def test_ppi_hiv_rule_not_usable_for_omeprazole_simvastatin():
    load_class_overview_interaction_pairs.cache_clear()
    pairs = load_class_overview_interaction_pairs()
    bad = [
        item for item in pairs
        if item.get("pair_id") == "proton_pump_inhibitors_ppis__ppis_can_decrease_the_absorption_of_atazanavir_del"
    ]
    assert not bad

    med_a = {
        "raw_name": "Omeprazole",
        "drug_classes": ["Proton Pump Inhibitor", "Cytochrome P450 3A4 Inhibitors"],
        "related": {"IN": ["omeprazole"]},
    }
    med_b = {
        "raw_name": "Simvastatin",
        "drug_classes": ["Cytochrome P450 3A4 Inhibitors", "HMG-CoA Reductase Inhibitors"],
        "related": {"IN": ["simvastatin"]},
    }
    assert find_curated_pair("omeprazole", "simvastatin", med_a, med_b) is None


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
