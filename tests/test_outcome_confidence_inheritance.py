"""Outcome confidence should inherit from linked interventions."""

from __future__ import annotations

from backend.services.reports.action_dashboard import build_action_dashboard, format_action_dashboard_text
from backend.services.reports.expected_clinical_outcomes import build_expected_clinical_outcomes
from backend.services.reports.evidence_provenance import confidence_label_from_percent


def test_bleeding_outcome_inherits_interaction_confidence():
    catalog = {
        "interactions": [{
            "drug_a": "ibuprofen",
            "drug_b": "warfarin",
            "pair_label": "Warfarin + Ibuprofen",
            "recommendation": "Stop ibuprofen",
            "outcome": "Major GI bleeding",
            "clinical_effect": "Increased bleeding risk",
            "recommendation_confidence": {
                "percent": 96,
                "label": confidence_label_from_percent(96),
                "clinical_urgency": "Immediate",
            },
        }],
    }
    report = build_expected_clinical_outcomes(
        {
            "current": {
                "component_scores": {"safety": 10},
                "interaction_count": 5,
            },
            "projected": {
                "component_scores": {"safety": 84},
                "interaction_count": 2,
            },
        },
        recommended_regimen={
            "regimen_plan": [
                {"medication": "Ibuprofen", "action": "Replace"},
                {"medication": "Warfarin", "action": "Continue"},
            ],
        },
        interaction_catalog=catalog,
    )
    bleeding = report["outcomes"][0]
    assert bleeding["label"] == "Bleeding risk"
    assert bleeding["recommendation_confidence"]["percent"] == 96
    assert bleeding["confidence_derived_from"] == "Warfarin + Ibuprofen"


def test_action_dashboard_groups_by_urgency_and_action():
    dashboard = build_action_dashboard(
        {
            "regimen_plan": [
                {"medication": "Ibuprofen", "action": "Replace"},
                {"medication": "Simvastatin", "action": "Stop"},
                {"medication": "Spironolactone", "action": "Temporarily Hold"},
                {"medication": "Metformin", "action": "Reduce"},
                {"medication": "Empagliflozin", "action": "Add"},
                {"medication": "Warfarin", "action": "Continue"},
            ],
        },
        interaction_catalog={
            "interactions": [{
                "drug_a": "ibuprofen",
                "drug_b": "warfarin",
                "clinical_urgency": "Immediate",
                "recommendation_confidence": {"clinical_urgency": "Immediate"},
            }],
        },
    )
    text = "\n".join(format_action_dashboard_text(dashboard))
    assert "Clinical Action Dashboard" in text
    assert "🚨 Immediate" in text
    assert "STOP" in text
    assert "■ REC-" in text or "■ Ibuprofen" in text
    assert "HOLD" in text
    assert "■ Spironolactone" in text
    assert "REDUCE" in text
    assert "ADD" in text
    assert "■ Empagliflozin" in text
    assert "Continue" not in text
