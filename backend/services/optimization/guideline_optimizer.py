"""
OpenRx Module: Guideline Optimizer (Medication Optimization Score)

HARDCODED
----------
• Active weights: Safety 50%, Cost 25%, Pill burden 25%
• PLANNED_WEIGHTS (documented future model — not used in scoring yet)
• Severity penalty bands and safety score floor
• Cost proxy: Cost Plus match coverage (not real formulary tiers)

DYNAMIC
-------
• Safety, pill-burden, and cost inputs from live clinical reports at runtime

NOT ENABLED
-----------
• Guideline adherence, interaction, and adherence score components (planned weights only)
"""

from __future__ import annotations

SAFETY_WEIGHT = 0.5
COST_WEIGHT = 0.25
BURDEN_WEIGHT = 0.25
SAFETY_SCORE_FLOOR = 20

PLANNED_WEIGHTS = {
    "safety": 0.40,
    "guideline_adherence": 0.20,
    "cost": 0.15,
    "interactions": 0.10,
    "pill_burden": 0.10,
    "adherence": 0.05,
}

_SEVERITY_PENALTY = {
    "none": 0,
    "low": 8,
    "moderate": 18,
    "high": 30,
    "needs_review": 12,
}


def _safety_score(clinical_bundle: dict) -> dict:
    interaction_report = clinical_bundle.get("interaction_report") or {}
    contraindication_report = clinical_bundle.get("contraindication_report") or {}
    allergy_report = clinical_bundle.get("allergy_report") or {}
    duplicate_report = clinical_bundle.get("duplicate_therapy_report") or {}
    dose_report = clinical_bundle.get("dose_adjustment_report") or {}

    interaction_severity = interaction_report.get("severity", "none")
    contraindication_severity = contraindication_report.get("overall_severity", "none")
    allergy_count = allergy_report.get("allergy_conflict_count", 0)
    allergy_caution_count = allergy_report.get("allergy_caution_count", 0)
    duplicate_count = duplicate_report.get("duplicate_therapy_count", 0)
    interaction_count = interaction_report.get("interaction_count", 0)
    contraindication_count = contraindication_report.get("contraindication_count", 0)
    renal_dose_count = (dose_report.get("renal") or {}).get("adjustment_count", 0)
    contra_meds = {
        (entry.get("medication") or "").strip().lower()
        for entry in (contraindication_report.get("contraindications") or [])
        if entry.get("medication")
    }
    for adj in (dose_report.get("renal") or {}).get("adjustments") or []:
        if adj.get("severity") != "high":
            continue
        med_key = (
            adj.get("matched_ingredient")
            or adj.get("medication")
            or ""
        ).strip().lower()
        med_token = med_key.split()[0] if med_key else ""
        if med_token and med_token not in contra_meds:
            contraindication_count += 1

    score = 100
    score -= _SEVERITY_PENALTY.get(interaction_severity, 10)
    score -= _SEVERITY_PENALTY.get(contraindication_severity, 0)
    score -= min(20, allergy_count * 10)
    score -= min(12, duplicate_count * 12)
    score -= min(10, max(0, interaction_count - 3) * 2)
    score -= min(10, max(0, contraindication_count - 1) * 4)
    score -= min(8, max(0, renal_dose_count - 1) * 3)
    score = max(SAFETY_SCORE_FLOOR, min(100, score))

    worst = interaction_severity
    if _SEVERITY_PENALTY.get(contraindication_severity, 0) > _SEVERITY_PENALTY.get(worst, 0):
        worst = contraindication_severity

    return {
        "safety_score": score,
        "worst_severity": worst,
        "allergy_conflicts": allergy_count,
        "allergy_cautions": allergy_caution_count,
        "duplicate_therapies": duplicate_count,
        "interaction_count": interaction_count,
        "contraindication_count": contraindication_count,
        "renal_dosing_issues": renal_dose_count,
        "score_floor": SAFETY_SCORE_FLOOR,
    }


def _risk_level(score: int) -> str:
    if score < 45:
        return "HIGH RISK"
    if score < 70:
        return "MODERATE RISK"
    return "LOW RISK"


def _optimization_score_category(score: float) -> str:
    if score >= 85:
        return "Excellent"
    if score >= 70:
        return "Good"
    if score >= 45:
        return "Needs optimization"
    return "Needs immediate intervention"


def _medication_safety_summary(safety: dict) -> dict:
    reasons: list[str] = []
    if safety.get("contraindication_count"):
        reasons.append(f"{safety['contraindication_count']} contraindications")
    if safety.get("allergy_conflicts"):
        reasons.append(f"{safety['allergy_conflicts']} allergy conflicts")
    if safety.get("interaction_count"):
        reasons.append(f"{safety['interaction_count']} interactions")
    if safety.get("renal_dosing_issues"):
        reasons.append(f"{safety['renal_dosing_issues']} renal dosing issues")
    if safety.get("duplicate_therapies"):
        reasons.append(f"{safety['duplicate_therapies']} duplicate therapies")

    score = safety["safety_score"]
    return {
        "risk_level": _risk_level(score),
        "safety_score": score,
        "reasons": reasons,
    }


def build_optimization_report(
    clinical_bundle: dict,
    pill_burden_report: dict,
    cost_report: dict | None = None,
) -> dict:
    cost_report = cost_report or {}

    safety = _safety_score(clinical_bundle)
    medication_safety = _medication_safety_summary(safety)
    burden_score = pill_burden_report.get("pill_burden_score", 100)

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
        "score_title": "Medication Optimization Score",
        "overall_score": overall,
        "overall_score_display": f"{overall:g} / 100",
        "score_category": _optimization_score_category(overall),
        "medication_safety": medication_safety,
        "weights": {
            "safety": SAFETY_WEIGHT,
            "cost": COST_WEIGHT,
            "pill_burden": BURDEN_WEIGHT,
        },
        "planned_weights": PLANNED_WEIGHTS,
        "weight_model_note": (
            "Active scoring uses safety, cost, and pill burden. "
            "Planned weights add guideline adherence, interactions, and adherence "
            "when those modules are enabled."
        ),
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
