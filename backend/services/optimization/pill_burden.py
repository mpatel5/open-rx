"""
Pill Burden Scoring — thresholds loaded from reference_db (AHRQ polypharmacy cites).
"""

from __future__ import annotations

from backend.clinical_config import pill_burden_config
from backend.services.normalization.sig_parser import get_med_sig


def _active_med_count(medications: list[dict]) -> int:
    return sum(1 for med in medications if med.get("status") == "found")


def _doses_by_time_of_day(med: dict) -> dict[str, float]:
    sig = get_med_sig(med)
    text = f"{sig.get('sig_text') or ''} {sig.get('drug_line') or ''}".lower()
    units = float(sig.get("units_per_dose") or 1.0)
    frequency = sig.get("frequency")
    schedule = {"morning": 0.0, "afternoon": 0.0, "evening": 0.0}

    if "morning and evening" in text or ("morning" in text and "evening" in text):
        schedule["morning"] += units
        schedule["evening"] += units
        return schedule

    if frequency == "BID":
        schedule["morning"] += units
        schedule["evening"] += units
    elif frequency == "TID":
        schedule["morning"] += units
        schedule["afternoon"] += units
        schedule["evening"] += units
    elif frequency == "QID":
        schedule["morning"] += units * 2
        schedule["evening"] += units * 2
    elif frequency == "QHS":
        schedule["evening"] += units
    else:
        if any(word in text for word in ("bedtime", "qhs", "nightly", "at night", "evening", " pm")):
            schedule["evening"] += units
        elif "afternoon" in text:
            schedule["afternoon"] += units
        elif "morning" in text:
            schedule["morning"] += units
        else:
            schedule["morning"] += units

    return schedule


def _aggregate_daily_schedule(medications: list[dict]) -> dict[str, float]:
    totals = {"morning": 0.0, "afternoon": 0.0, "evening": 0.0}
    for med in medications:
        if med.get("status") != "found":
            continue
        for period, count in _doses_by_time_of_day(med).items():
            totals[period] += count
    return {key: (int(value) if value == int(value) else round(value, 1)) for key, value in totals.items()}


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

    daily_schedule = _aggregate_daily_schedule(medications)
    tablets_per_day = sum(daily_schedule.values()) or current_count

    return {
        "current_daily_pill_estimate": current_count,
        "tablets_per_day": tablets_per_day,
        "daily_schedule": daily_schedule,
        "optimized_daily_pill_estimate": optimized_count,
        "potential_pill_reduction": current_count - optimized_count,
        "pill_burden_score": current_score,
        "optimized_pill_burden_score": optimized_score,
        "burden_category": category,
        "polypharmacy_flag": current_count >= poly_threshold,
        "reference_url": cfg.get("reference_url"),
        "source": cfg.get("source"),
        "notes": (
            "Each medication is counted as one daily pill in MVP mode unless sig timing "
            "supports morning/afternoon/evening schedule estimates."
        ),
    }
