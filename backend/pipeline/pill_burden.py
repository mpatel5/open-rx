"""
Pill Burden Scoring

Estimates regimen complexity from the number of distinct medications and
potential savings from combination-pill opportunities.

MVP assumptions:
  - Each listed medication counts as one daily pill unless dosing data says otherwise
  - Combination suggestions reduce the count by (ingredients merged - 1)
  - Score is 0–100 where higher = simpler regimen (less pill burden)
"""

# Spec target: Score = 0.5×Safety + 0.25×Cost + 0.25×PillBurden
# This module produces the PillBurden component only.

POLYPHARMACY_THRESHOLD = 5   # common clinical cutoff for medication review
HIGH_BURDEN_THRESHOLD = 10


def _active_med_count(medications: list[dict]) -> int:
    return sum(1 for med in medications if med.get("status") == "found")


def score_pill_burden(
    medications: list[dict],
    combination_report: dict | None = None,
) -> dict:
    combination_report = combination_report or {}
    current_count = _active_med_count(medications)

    # Sum possible pill reductions if every combo suggestion were adopted.
    potential_reduction = sum(
        suggestion.get("pill_burden_reduction", 0)
        for suggestion in combination_report.get("suggestions", [])
    )
    optimized_count = max(1, current_count - potential_reduction)

    # Linear scale: 1 med → 100, each additional med subtracts 8 points.
    def burden_score(pill_count: int) -> int:
        if pill_count <= 0:
            return 100
        return max(0, min(100, 100 - ((pill_count - 1) * 8)))

    current_score = burden_score(current_count)
    optimized_score = burden_score(optimized_count)

    if current_count >= HIGH_BURDEN_THRESHOLD:
        category = "high"
    elif current_count >= POLYPHARMACY_THRESHOLD:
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
        "polypharmacy_flag": current_count >= POLYPHARMACY_THRESHOLD,
        "notes": (
            "Each medication is counted as one daily pill in MVP mode. "
            "Combination suggestions show best-case reduction if merged."
        ),
    }
