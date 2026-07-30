"""Tests for optimization impact dashboard and regimen re-analysis."""

from __future__ import annotations

from backend.services.optimization.regimen_analyzer import (
    build_optimized_medications,
    compare_regimen_analyses,
    extract_regimen_metrics,
)
from backend.services.optimization.optimized_regimen import (
    build_recommended_regimen,
    format_recommended_regimen_text,
)
from backend.services.reports.optimization_impact_dashboard import (
    build_optimization_impact_dashboard,
    format_optimization_impact_dashboard,
)


def _medications():
    names = [
        "warfarin", "aspirin", "metformin", "glipizide", "simvastatin",
        "atorvastatin", "ibuprofen", "zolpidem",
    ]
    return [
        {"generic_name": name, "raw_name": name.title(), "status": "found", "related": {"IN": [name]}}
        for name in names
    ]


def test_regimen_plan_has_action_and_reason():
    optimization_report = {
        "overall_score": 31,
        "safety_details": {"interaction_count": 17},
        "pill_burden_details": {"tablets_per_day": 18},
    }
    projection = {
        "current": {
            "interaction_count": 17,
            "duplicate_therapy_count": 1,
            "component_scores": {},
        },
        "projected": {
            "interaction_count": 8,
            "overall_score": 55,
            "duplicate_therapy_count": 0,
            "component_scores": {},
        },
    }
    regimen = build_recommended_regimen(
        _medications(),
        duplicate_therapy_report={
            "duplicates": [{
                "drug1": "atorvastatin",
                "drug2": "simvastatin",
                "shared_therapeutic_classes": ["statin"],
            }],
        },
        deprescribing_report={"findings": [{"matched_medications": ["Zolpidem"]}]},
        guideline_report={"findings": [{"recommendation": "Add SGLT2 inhibitor"}]},
        optimization_report=optimization_report,
        optimization_projection=projection,
        patient={"conditions": ["Atrial fibrillation"]},
    )
    plan = regimen.get("regimen_plan") or []
    assert plan
    warfarin = next(row for row in plan if "warfarin" in row["medication"].lower())
    assert warfarin["action"] == "Continue"

    simvastatin = next(row for row in plan if "simvastatin" in row["medication"].lower())
    assert simvastatin["action"] == "Stop"

    optimized = build_optimized_medications(_medications(), regimen)
    optimized_names = {(med.get("generic_name") or "").lower() for med in optimized}
    assert "simvastatin" not in optimized_names
    assert "ibuprofen" not in optimized_names
    assert "empagliflozin" in optimized_names

    text = "\n".join(format_recommended_regimen_text(regimen))
    assert "Medication" in text and "Action" in text and "Reason" in text


def test_compare_regimen_analyses_improvements():
    current = {
        "overall_score": 31.2,
        "interaction_count": 17,
        "contraindication_count": 5,
        "duplicate_therapy_count": 1,
        "tablets_per_day": 18,
        "monthly_cost": 538,
    }
    optimized = {
        "metrics": {
            "overall_score": 55.0,
            "interaction_count": 8,
            "contraindication_count": 2,
            "duplicate_therapy_count": 0,
            "tablets_per_day": 11,
            "monthly_cost": 516,
        },
    }
    comparison = compare_regimen_analyses(
        current,
        optimized,
        recommended_regimen={
            "changes": [{"action": "stop", "medication": "Simvastatin", "rationale": "Duplicate statin therapy"}],
        },
        monthly_cost_current=538,
    )
    assert comparison["projected"]["interaction_count"] == 8
    assert comparison["projected"]["duplicate_therapy_count"] == 0
    improvements = comparison.get("improvements") or []
    assert any("interaction" in item.lower() for item in improvements)
    assert any("Duplicate" in item for item in improvements)


def test_dashboard_format_shows_before_after_columns():
    dashboard = build_optimization_impact_dashboard(
        {
            "current": {
                "overall_score": 31.2,
                "interaction_count": 17,
                "contraindication_count": 5,
                "duplicate_therapy_count": 1,
                "renal_dose_issues": 4,
                "hepatic_dose_issues": 4,
                "deprescribing_findings": 3,
                "tablets_per_day": 18,
                "component_scores": {"safety": 20, "cost": 85, "pill_burden": 0},
            },
            "projected": {
                "overall_score": 55.0,
                "interaction_count": 8,
                "contraindication_count": 2,
                "duplicate_therapy_count": 0,
                "renal_dose_issues": 3,
                "hepatic_dose_issues": 3,
                "deprescribing_findings": 1,
                "tablets_per_day": 11,
                "component_scores": {"safety": 45, "cost": 88, "pill_burden": 40},
            },
            "monthly_cost_current": 538,
            "improvements": [
                "9 interactions eliminated",
                "Duplicate therapy removed",
                "Optimization score +23.8",
            ],
        },
        duplicate_therapy_report={"duplicate_therapy_count": 1},
        guideline_report={"findings": [{}]},
        recommended_regimen={"changes": [{"action": "stop", "medication": "simvastatin", "rationale": "Duplicate statin therapy"}]},
    )
    text = "\n".join(format_optimization_impact_dashboard(dashboard))
    assert "Optimization Impact" in text
    assert "Current Patient" in text
    assert "Recommended Regimen" in text
    assert "Interactions:" in text
    assert "17" in text and "8" in text
    assert "✓ 9 interactions eliminated" in text


def test_extract_regimen_metrics_includes_duplicate_count():
    metrics = extract_regimen_metrics(
        {
            "duplicate_therapy_report": {"duplicate_therapy_count": 2},
            "deprescribing_report": {"findings": [{}], "deprescribing_finding_count": 1},
            "dose_adjustment_report": {"hepatic": {"adjustment_count": 3}},
        },
        {"tablets_per_day": 12},
        {
            "overall_score": 40,
            "safety_details": {
                "interaction_count": 10,
                "contraindication_count": 2,
                "renal_dosing_issues": 1,
            },
            "component_scores": {"safety": 30},
        },
    )
    assert metrics["duplicate_therapy_count"] == 2
    assert metrics["interaction_count"] == 10
