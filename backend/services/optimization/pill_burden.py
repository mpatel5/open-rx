"""
Pill Burden Scoring — thresholds loaded from reference_db (AHRQ polypharmacy cites).
"""

from __future__ import annotations

from backend.clinical_config import pill_burden_config


def _active_med_count(medications: list[dict]) -> int:
    return sum(1 for med in medications if med.get("status") == "found")


def score_pill_burden(
    medications: list[dict],
    combination_report: dict | None = None,
) -> dict:
    cfg = pill_burden_config()
    poly_threshold = int(cfg["polypharmacy_threshold"])
    high_threshold = int(cfg["high_burden_threshold"])
    penalty = int(cfg["score_per_extra_pill_penalty"])

    combination_report = combination_report or {}
    current_count = _active_med_count(medications)

    potential_reduction = sum(
        suggestion.get("pill_burden_reduction", 0)
        for suggestion in combination_report.get("suggestions", [])
    )
    optimized_count = max(1, current_count - potential_reduction)

    def burden_score(pill_count: int) -> int:
        if pill_count <= 0:
            return 100
        return max(0, min(100, 100 - ((pill_count - 1) * penalty)))

    current_score = burden_score(current_count)
    optimized_score = burden_score(optimized_count)

    if current_count >= high_threshold:
        category = "high"
    elif current_count >= poly_threshold:
        category = "moderate"
    else:
        category = "low"

    return {
        "current_daily_pill_estimate": current_count,
        "optimized_daily_pill_estimate": optimized_count,
        "potential_pill_reduction": current_count - optimized_count,
        "pill_burden_score": current_score,
        "optimized_pill_burden_score": optimized_score,
        "burden_category": category,
        "polypharmacy_flag": current_count >= poly_threshold,
        "reference_url": cfg.get("reference_url"),
        "source": cfg.get("source"),
        "notes": (
            "Each medication is counted as one daily pill in MVP mode. "
            "Combination suggestions show best-case reduction if merged."
        ),
    }
