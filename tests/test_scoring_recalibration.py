"""Tests for recalibrated optimization scoring and expected outcomes."""

from __future__ import annotations

from backend.services.optimization.guideline_optimizer import (
    compute_metric_driven_safety_score,
    compute_weighted_overall_score,
)
from backend.services.optimization.regimen_analyzer import compare_regimen_analyses
from backend.services.reports.expected_clinical_outcomes import (
    build_expected_clinical_outcomes,
    format_expected_clinical_outcomes_text,
)


def test_metric_driven_safety_improves_with_optimization():
    current = {
        "interaction_count": 17,
        "contraindication_count": 5,
        "duplicate_therapy_count": 1,
        "renal_dose_issues": 4,
        "hepatic_dose_issues": 4,
        "deprescribing_findings": 3,
        "interaction_severity": "high",
        "contraindication_severity": "high",
    }
    projected = {
        "interaction_count": 6,
        "contraindication_count": 2,
        "duplicate_therapy_count": 0,
        "renal_dose_issues": 4,
        "hepatic_dose_issues": 2,
        "deprescribing_findings": 1,
        "interaction_severity": "high",
        "contraindication_severity": "moderate",
    }
    current_safety = compute_metric_driven_safety_score(current)
    projected_safety = compute_metric_driven_safety_score(projected)
    assert projected_safety > current_safety + 25
    assert projected_safety > 75


def test_compare_recalibrates_overall_score():
    current = {
        "interaction_count": 17,
        "contraindication_count": 5,
        "duplicate_therapy_count": 1,
        "renal_dose_issues": 4,
        "hepatic_dose_issues": 4,
        "deprescribing_findings": 3,
        "component_scores": {"safety": 20, "cost": 92, "pill_burden": 0},
        "overall_score": 33,
        "tablets_per_day": 18,
        "monthly_cost": 546,
    }
    optimized = {
        "metrics": {
            "interaction_count": 6,
            "contraindication_count": 2,
            "duplicate_therapy_count": 0,
            "renal_dose_issues": 4,
            "hepatic_dose_issues": 2,
            "deprescribing_findings": 1,
            "tablets_per_day": 11,
            "monthly_cost": 514,
        },
        "optimization_report": {
            "component_scores": {"safety": 70, "cost": 100, "pill_burden": 62},
        },
    }
    comparison = compare_regimen_analyses(current, optimized, monthly_cost_current=546)
    assert comparison["projected"]["component_scores"]["safety"] > 70
    assert comparison["projected"]["overall_score"] > 65
    assert any("Renal dose issue count unchanged" in note for note in comparison.get("metric_notes") or [])


def test_expected_clinical_outcomes_format():
    report = build_expected_clinical_outcomes(
        {
            "current": {
                "overall_score": 31,
                "tablets_per_day": 18,
                "monthly_cost": 546,
                "component_scores": {"safety": 22},
            },
            "projected": {
                "overall_score": 78,
                "tablets_per_day": 11,
                "monthly_cost": 514,
                "monthly_cost_savings": 32,
                "component_scores": {"safety": 82},
            },
        },
        recommended_regimen={
            "regimen_plan": [
                {"medication": "Ibuprofen", "action": "Replace"},
                {"medication": "Empagliflozin", "action": "Add"},
                {"medication": "Warfarin", "action": "Continue"},
            ],
        },
    )
    text = format_expected_clinical_outcomes_text(report)
    assert "Expected Clinical Outcomes" in text
    assert "Bleeding risk" in text
    assert "★" in text
