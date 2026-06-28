"""
Optimization Engine (Deterministic)

Combines safety and pill-burden signals into a weighted score.
Cost weighting is reserved for when formulary-aware pricing is available.

Spec formula:
  Score = 0.5 × Safety + 0.25 × Cost + 0.25 × PillBurden
"""

from __future__ import annotations

SAFETY_WEIGHT = 0.5
COST_WEIGHT = 0.25
BURDEN_WEIGHT = 0.25


def _severity_penalty(severity: str) -> int:
    """Map qualitative severity to a safety sub-score (0–100, higher is safer)."""
    return {
        "none": 100,
        "low": 85,
        "moderate": 60,
        "high": 30,
    }.get(severity, 70)


def _safety_score(clinical_bundle: dict) -> dict:
    """
    Derive one safety number from the highest-severity findings
    across interactions, contraindications, allergies, and duplicates.
    """
    interaction_severity = (
        clinical_bundle.get("interaction_report") or {}
    ).get("severity", "none")

    contraindication_severity = (
        clinical_bundle.get("contraindication_report") or {}
    ).get("overall_severity", "none")

    allergy_count = (
        clinical_bundle.get("allergy_report") or {}
    ).get("allergy_conflict_count", 0)

    duplicate_count = (
        clinical_bundle.get("duplicate_therapy_report") or {}
    ).get("duplicate_therapy_count", 0)

    # Start from the worst categorical severity, then apply numeric penalties.
    worst = interaction_severity
    for candidate in (contraindication_severity,):
        if _severity_penalty(candidate) < _severity_penalty(worst):
            worst = candidate

    score = _severity_penalty(worst)
    score -= min(30, allergy_count * 15)
    score -= min(20, duplicate_count * 20)
    score = max(0, min(100, score))

    return {
        "safety_score": score,
        "worst_severity": worst,
        "allergy_conflicts": allergy_count,
        "duplicate_therapies": duplicate_count,
    }


def build_optimization_report(
    clinical_bundle: dict,
    pill_burden_report: dict,
    cost_report: dict | None = None,
) -> dict:
    cost_report = cost_report or {}

    safety = _safety_score(clinical_bundle)
    burden_score = pill_burden_report.get("pill_burden_score", 100)

    # Placeholder until CMS formulary tiers are wired in.
    priced = cost_report.get("medications_with_costplus_matches", 0)
    checked = cost_report.get("total_medications_checked", 0)
    cost_score = int((priced / checked) * 100) if checked else 50

    overall = round(
        SAFETY_WEIGHT * safety["safety_score"]
        + COST_WEIGHT * cost_score
        + BURDEN_WEIGHT * burden_score,
        1,
    )

    return {
        "overall_score": overall,
        "weights": {
            "safety": SAFETY_WEIGHT,
            "cost": COST_WEIGHT,
            "pill_burden": BURDEN_WEIGHT,
        },
        "component_scores": {
            "safety": safety["safety_score"],
            "cost": cost_score,
            "pill_burden": burden_score,
        },
        "safety_details": safety,
        "pill_burden_details": pill_burden_report,
        "cost_note": (
            "Cost score uses Cost Plus match coverage as a proxy until "
            "insurance formulary tiers are integrated."
        ),
    }
