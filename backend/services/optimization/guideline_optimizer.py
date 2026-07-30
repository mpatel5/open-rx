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
SAFETY_SCORE_FLOOR = 10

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

_SEVERITY_RANK = {
    "none": 0,
    "low": 1,
    "needs_review": 1,
    "moderate": 2,
    "high": 3,
}


def _cap_severity(reported: str, count: int, *, low_at: int, moderate_at: int) -> str:
    """Reduce reported severity when issue volume is lower after optimization."""
    if count <= 0:
        return "none"
    rank = _SEVERITY_RANK.get(reported or "none", 1)
    if count <= low_at:
        rank = min(rank, _SEVERITY_RANK["low"])
    elif count <= moderate_at:
        rank = min(rank, _SEVERITY_RANK["moderate"])
    for label, value in _SEVERITY_RANK.items():
        if value == rank:
            return label
    return reported or "none"


def compute_metric_driven_safety_score(metrics: dict) -> float:
    """Count-based safety subscore aligned with optimization impact metrics."""
    interaction_count = int(metrics.get("interaction_count") or 0)
    contraindication_count = int(metrics.get("contraindication_count") or 0)
    duplicate_count = int(metrics.get("duplicate_therapy_count") or 0)
    renal_count = int(metrics.get("renal_dose_issues") or 0)
    hepatic_count = int(metrics.get("hepatic_dose_issues") or 0)
    deprescribing_count = int(metrics.get("deprescribing_findings") or 0)

    penalty = (
        interaction_count * 1.0
        + contraindication_count * 1.8
        + duplicate_count * 12.0
        + max(0, renal_count - 1) * 1.2
        + hepatic_count * 0.8
        + deprescribing_count * 1.0
    )
    return round(max(SAFETY_SCORE_FLOOR, min(100.0, 100.0 - penalty)), 1)


def optimization_safety_improvement_credit(current: dict, projected: dict) -> float:
    """Credit for resolved high-value safety issues after optimization."""
    credit = 0.0
    credit += max(0, int(current.get("interaction_count") or 0) - int(projected.get("interaction_count") or 0)) * 2.2
    credit += max(0, int(current.get("contraindication_count") or 0) - int(projected.get("contraindication_count") or 0)) * 3.5
    if int(current.get("duplicate_therapy_count") or 0) > int(projected.get("duplicate_therapy_count") or 0):
        credit += 14.0
    credit += max(0, int(current.get("deprescribing_findings") or 0) - int(projected.get("deprescribing_findings") or 0)) * 2.8
    credit += max(0, int(current.get("hepatic_dose_issues") or 0) - int(projected.get("hepatic_dose_issues") or 0)) * 2.5
    return credit


def compute_weighted_overall_score(component_scores: dict) -> float:
    safety = float(component_scores.get("safety") or 0)
    cost = float(component_scores.get("cost") or 0)
    pill = float(component_scores.get("pill_burden") or 0)
    return round(
        SAFETY_WEIGHT * safety + COST_WEIGHT * cost + BURDEN_WEIGHT * pill,
        1,
    )


def _safety_score(clinical_bundle: dict) -> dict:
    interaction_report = clinical_bundle.get("interaction_report") or {}
    contraindication_report = clinical_bundle.get("contraindication_report") or {}
    allergy_report = clinical_bundle.get("allergy_report") or {}
    duplicate_report = clinical_bundle.get("duplicate_therapy_report") or {}
    dose_report = clinical_bundle.get("dose_adjustment_report") or {}

    allergy_count = allergy_report.get("allergy_conflict_count", 0)
    allergy_caution_count = allergy_report.get("allergy_caution_count", 0)
    duplicate_count = duplicate_report.get("duplicate_therapy_count", 0)
    interaction_count = interaction_report.get("interaction_count", 0)
    contraindication_count = contraindication_report.get("contraindication_count", 0)

    interaction_severity = _cap_severity(
        interaction_report.get("severity", "none"),
        interaction_count,
        low_at=4,
        moderate_at=10,
    )
    contraindication_severity = _cap_severity(
        contraindication_report.get("overall_severity", "none"),
        contraindication_count,
        low_at=2,
        moderate_at=4,
    )
    renal_dose_count = (dose_report.get("renal") or {}).get("adjustment_count", 0)
    contra_meds = {
        (entry.get("medication") or "").strip().lower()
        for entry in (contraindication_report.get("contraindications") or [])
        if entry.get("medication")
    }
    renal_function = (dose_report.get("renal") or {}).get("renal_function") or {}
    egfr = renal_function.get("egfr")
    for adj in (dose_report.get("renal") or {}).get("adjustments") or []:
        if adj.get("severity") != "high":
            continue
        action = (adj.get("action") or "").lower()
        if egfr is not None and egfr >= 30 and action in {
            "reduce_dose", "limit_dose", "monitor", "adjust",
        }:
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
    breakdown: list[dict] = []

    interaction_penalty = _SEVERITY_PENALTY.get(interaction_severity, 10)
    if interaction_penalty:
        score -= interaction_penalty
        breakdown.append({
            "component": "interaction_severity",
            "label": f"Interaction severity ({interaction_severity})",
            "penalty": interaction_penalty,
        })

    contra_penalty = _SEVERITY_PENALTY.get(contraindication_severity, 0)
    if contra_penalty:
        score -= contra_penalty
        breakdown.append({
            "component": "contraindication_severity",
            "label": f"Contraindication severity ({contraindication_severity})",
            "penalty": contra_penalty,
        })

    allergy_penalty = min(20, allergy_count * 10)
    if allergy_penalty:
        score -= allergy_penalty
        breakdown.append({
            "component": "allergy_conflicts",
            "label": f"Allergy conflicts ({allergy_count})",
            "penalty": allergy_penalty,
        })

    duplicate_penalty = min(12, duplicate_count * 12)
    if duplicate_penalty:
        score -= duplicate_penalty
        breakdown.append({
            "component": "duplicate_therapy",
            "label": f"Duplicate therapies ({duplicate_count})",
            "penalty": duplicate_penalty,
        })

    extra_interaction_penalty = min(14, max(0, interaction_count - 2) * 1.8)
    if extra_interaction_penalty:
        score -= extra_interaction_penalty
        breakdown.append({
            "component": "interaction_volume",
            "label": f"Additional interactions beyond 3 ({interaction_count})",
            "penalty": extra_interaction_penalty,
        })

    extra_contra_penalty = min(16, max(0, contraindication_count - 1) * 3.5)
    if extra_contra_penalty:
        score -= extra_contra_penalty
        breakdown.append({
            "component": "contraindication_volume",
            "label": f"Additional contraindications beyond 1 ({contraindication_count})",
            "penalty": extra_contra_penalty,
        })

    renal_penalty = min(8, max(0, renal_dose_count - 1) * 3)
    if renal_penalty:
        score -= renal_penalty
        breakdown.append({
            "component": "renal_dosing",
            "label": f"Renal dosing issues ({renal_dose_count})",
            "penalty": renal_penalty,
        })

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
        "score_breakdown": breakdown,
        "starting_score": 100,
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


def _build_overall_score_breakdown(
    safety: dict,
    cost_score: int,
    burden_score: int,
    overall: float,
) -> list[dict]:
    lines: list[dict] = []
    safety_score = safety.get("safety_score", 100)
    lines.append({
        "component": "safety",
        "label": f"Safety subscore ({safety_score}/100, weight {int(SAFETY_WEIGHT * 100)}%)",
        "contribution": round(SAFETY_WEIGHT * safety_score, 1),
        "weighted_input": safety_score,
        "weight": SAFETY_WEIGHT,
    })
    for item in safety.get("score_breakdown") or []:
        lines.append({
            "component": item.get("component"),
            "label": item.get("label"),
            "penalty": item.get("penalty"),
            "parent": "safety",
        })
    lines.append({
        "component": "cost",
        "label": f"Cost proxy subscore ({cost_score}/100, weight {int(COST_WEIGHT * 100)}%)",
        "contribution": round(COST_WEIGHT * cost_score, 1),
        "weighted_input": cost_score,
        "weight": COST_WEIGHT,
    })
    lines.append({
        "component": "pill_burden",
        "label": f"Pill burden subscore ({burden_score}/100, weight {int(BURDEN_WEIGHT * 100)}%)",
        "contribution": round(BURDEN_WEIGHT * burden_score, 1),
        "weighted_input": burden_score,
        "weight": BURDEN_WEIGHT,
    })
    lines.append({
        "component": "overall",
        "label": "Weighted overall score",
        "contribution": overall,
    })
    return lines


def build_publishable_score_methodology(optimization_report: dict | None) -> dict:
    """Formal Medication Optimization Score (MOS) model for publication and reviewer transparency."""
    report = optimization_report or {}
    overall = report.get("overall_score")
    components = report.get("component_scores") or {}
    weights = report.get("weights") or {}
    safety_details = report.get("safety_details") or {}

    safety = float(components.get("safety") or 0)
    cost = float(components.get("cost") or 0)
    pill = float(components.get("pill_burden") or 0)

    safety_weight = float(weights.get("safety") or SAFETY_WEIGHT)
    cost_weight = float(weights.get("cost") or COST_WEIGHT)
    burden_weight = float(weights.get("pill_burden") or BURDEN_WEIGHT)

    active_components = [
        {
            "label": "Safety",
            "earned": round(safety * safety_weight, 1),
            "max_points": round(safety_weight * 100, 1),
            "weight_pct": round(safety_weight * 100),
            "subscore": safety,
            "status": "active",
        },
        {
            "label": "Cost",
            "earned": round(cost * cost_weight, 1),
            "max_points": round(cost_weight * 100, 1),
            "weight_pct": round(cost_weight * 100),
            "subscore": cost,
            "status": "active",
        },
        {
            "label": "Pill burden",
            "earned": round(pill * burden_weight, 1),
            "max_points": round(burden_weight * 100, 1),
            "weight_pct": round(burden_weight * 100),
            "subscore": pill,
            "status": "active",
        },
    ]

    target_model = [
        {"label": "Safety", "weight_pct": 50, "max_points": 50},
        {"label": "Guideline adherence", "weight_pct": 15, "max_points": 15},
        {"label": "Monitoring", "weight_pct": 10, "max_points": 10},
        {"label": "Cost", "weight_pct": 15, "max_points": 15},
        {"label": "Pill burden", "weight_pct": 10, "max_points": 10},
    ]

    safety_penalty_taxonomy = [
        {
            "id": "interaction_severity",
            "label": "Interaction severity",
            "description": "Tiered penalty from highest interaction severity (none → critical)",
        },
        {
            "id": "contraindication_severity",
            "label": "Contraindications",
            "description": "Tiered penalty from contraindication severity and count",
        },
        {
            "id": "allergy_conflicts",
            "label": "Allergy conflicts",
            "description": "10 points per documented allergy conflict (max 20)",
        },
        {
            "id": "duplicate_therapy",
            "label": "Duplicate therapy",
            "description": "12 points per duplicate therapeutic class (max 12)",
        },
        {
            "id": "interaction_volume",
            "label": "Interaction volume",
            "description": "Incremental penalty beyond the first two interactions",
        },
        {
            "id": "contraindication_volume",
            "label": "Contraindication volume",
            "description": "Incremental penalty beyond the first contraindication",
        },
        {
            "id": "renal_dosing",
            "label": "Renal dosing",
            "description": "Penalty for renal dose adjustments beyond the first",
        },
        {
            "id": "beers_deprescribing",
            "label": "Beers / deprescribing",
            "description": "Captured via deprescribing findings and safety subscore",
        },
        {
            "id": "guideline_gaps",
            "label": "Guideline gaps",
            "description": "Planned v2 component — guideline-directed therapy adherence",
        },
    ]

    equations = [
        "Medication Optimization Score (MOS) v1: Overall = (Safety × 0.50) + (Cost × 0.25) + (PillBurden × 0.25)",
        "Safety subscore = 100 − Σ(severity penalties) − allergy penalties − duplicate therapy − excess interaction/contraindication volume − renal dosing (floor 10)",
        "Cost subscore = (Cost Plus priced medications / total medications checked) × 100",
        "Pill burden subscore = regimen pill-burden score (0–100; higher = simpler regimen)",
        "Target model (v2, planned): Overall = Safety×0.50 + Guideline×0.15 + Monitoring×0.10 + Cost×0.15 + PillBurden×0.10",
    ]

    return {
        "brand": "Medication Optimization Score (MOS)",
        "overall_score": overall,
        "model": "active_v1",
        "components": active_components,
        "target_model": target_model,
        "safety_penalty_taxonomy": safety_penalty_taxonomy,
        "safety_penalties_applied": safety_details.get("score_breakdown") or [],
        "equations": equations,
        "note": report.get("weight_model_note"),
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
        "score_breakdown": _build_overall_score_breakdown(
            safety, cost_score, burden_score, overall,
        ),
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
        "publishable_methodology": build_publishable_score_methodology({
            "overall_score": overall,
            "component_scores": {
                "safety": safety["safety_score"],
                "cost": cost_score,
                "pill_burden": burden_score,
            },
            "weights": {
                "safety": SAFETY_WEIGHT,
                "cost": COST_WEIGHT,
                "pill_burden": BURDEN_WEIGHT,
            },
            "safety_details": safety,
            "weight_model_note": (
                "Active scoring uses safety, cost, and pill burden. "
                "Planned weights add guideline adherence, interactions, and adherence "
                "when those modules are enabled."
            ),
        }),
    }
