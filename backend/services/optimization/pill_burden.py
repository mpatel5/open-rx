"""
Pill Burden Scoring —  thresholds loaded from reference_db (AHRQ polypharmacy cites).
"""

from __future__ import annotations

from backend.clinical_config import pill_burden_config
from backend.services.normalization.sig_parser import get_med_sig

SCHEDULE_LABELS = {
    "morning": "Morning",
    "lunch": "Lunch",
    "dinner": "Dinner",
    "bedtime": "Bedtime",
}


def _active_med_count(medications: list[dict]) -> int:
    return sum(1 for med in medications if med.get("status") == "found")


def _doses_by_time_of_day(med: dict) -> dict[str, float]:
    sig = get_med_sig(med)
    text = f"{sig.get('sig_text') or ''} {sig.get('drug_line') or ''}".lower()
    units = float(sig.get("units_per_dose") or 1.0)
    frequency = sig.get("frequency")
    schedule = {"morning": 0.0, "lunch": 0.0, "dinner": 0.0, "bedtime": 0.0}

    bedtime_words = ("bedtime", "qhs", "nightly", "at night", " hs")
    dinner_words = ("evening", " pm", "with dinner", "supper")
    lunch_words = ("lunch", "noon", "midday", "afternoon")

    if "morning and evening" in text or ("morning" in text and "evening" in text):
        schedule["morning"] += units
        schedule["dinner"] += units
        return schedule

    if frequency == "BID":
        schedule["morning"] += units
        schedule["dinner"] += units
    elif frequency == "TID":
        schedule["morning"] += units
        schedule["lunch"] += units
        schedule["dinner"] += units
    elif frequency == "QID":
        schedule["morning"] += units
        schedule["lunch"] += units
        schedule["dinner"] += units
        schedule["bedtime"] += units
    elif frequency == "QHS":
        schedule["bedtime"] += units
    else:
        if any(word in text for word in bedtime_words):
            schedule["bedtime"] += units
        elif any(word in text for word in lunch_words):
            schedule["lunch"] += units
        elif any(word in text for word in dinner_words):
            schedule["dinner"] += units
        elif "morning" in text:
            schedule["morning"] += units
        else:
            schedule["morning"] += units

    return schedule


def _aggregate_daily_schedule(medications: list[dict]) -> dict[str, float]:
    totals = {"morning": 0.0, "lunch": 0.0, "dinner": 0.0, "bedtime": 0.0}
    for med in medications:
        if med.get("status") != "found":
            continue
        for period, count in _doses_by_time_of_day(med).items():
            totals[period] += count
    return {
        key: (int(value) if value == int(value) else round(value, 1))
        for key, value in totals.items()
    }


def _schedule_display(schedule: dict[str, float]) -> str:
    parts = []
    for key, label in SCHEDULE_LABELS.items():
        count = schedule.get(key) or 0
        if count:
            count_text = int(count) if count == int(count) else count
            parts.append(f"{label}: {count_text}")
    return " | ".join(parts) if parts else ""


def _simplification_suggestions(
    medications: list[dict],
    *,
    duplicate_therapy_report: dict | None = None,
    combination_report: dict | None = None,
    deprescribing_report: dict | None = None,
) -> list[str]:
    suggestions: list[str] = []

    for dup in (duplicate_therapy_report or {}).get("duplicates") or []:
        pair = dup.get("pair_label") or f"{dup.get('drug1')} + {dup.get('drug2')}"
        suggestions.append(f"Stop duplicate therapy: {pair}")

    for item in (combination_report or {}).get("suggestions") or []:
        label = item.get("suggestion") or item.get("label")
        if label:
            suggestions.append(label)

    for finding in (deprescribing_report or {}).get("findings") or []:
        meds = ", ".join(finding.get("matched_medications") or []) or "selected medication"
        action = (finding.get("action") or "deprescribe").replace("_", " ")
        suggestions.append(f"Consider {action} for {meds} to reduce pill burden")

    active = _active_med_count(medications)
    cfg = pill_burden_config()
    if active >= int(cfg.get("polypharmacy_threshold", 5)):
        suggestions.append(
            "Consolidate dosing times where possible (e.g., morning and bedtime clusters)."
        )
        suggestions.append(
            "Review PRN and sedative-hypnotic medications for deprescribing opportunities."
        )

    return list(dict.fromkeys(suggestions))[:6]


def score_pill_burden(
    medications: list[dict],
    combination_report: dict | None = None,
    *,
    duplicate_therapy_report: dict | None = None,
    deprescribing_report: dict | None = None,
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
    simplification = _simplification_suggestions(
        medications,
        duplicate_therapy_report=duplicate_therapy_report,
        combination_report=combination_report,
        deprescribing_report=deprescribing_report,
    )

    return {
        "current_daily_pill_estimate": current_count,
        "tablets_per_day": tablets_per_day,
        "daily_schedule": daily_schedule,
        "schedule_labels": SCHEDULE_LABELS,
        "schedule_display": _schedule_display(daily_schedule),
        "simplification_suggestions": simplification,
        "optimized_daily_pill_estimate": optimized_count,
        "potential_pill_reduction": current_count - optimized_count,
        "pill_burden_score": current_score,
        "optimized_pill_burden_score": optimized_score,
        "burden_category": category,
        "polypharmacy_flag": current_count >= poly_threshold,
        "reference_url": cfg.get("reference_url"),
        "source": cfg.get("source"),
        "notes": (
            "Tablet counts are estimated from sig timing when available "
            "(Morning / Lunch / Dinner / Bedtime)."
        ),
    }
