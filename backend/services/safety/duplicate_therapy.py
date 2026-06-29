"""
Duplicate Therapy Detection
Flags separate prescriptions that share the same active ingredient.
"""

from __future__ import annotations

from itertools import combinations


def _normalize_text(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _get_active_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])

    normalized = {
        _normalize_text(item)
        for item in ingredients
        if item
    }

    if normalized:
        return normalized

    fallback = _normalize_text(med.get("generic_name") or med.get("raw_name"))
    return {fallback} if fallback else set()


def check_duplicate_therapy(medications: list[dict]) -> dict:
    duplicates = []

    for med_a, med_b in combinations(medications, 2):
        if med_a.get("status") != "found" or med_b.get("status") != "found":
            continue

        ingredients_a = _get_active_ingredients(med_a)
        ingredients_b = _get_active_ingredients(med_b)

        shared_ingredients = sorted(ingredients_a.intersection(ingredients_b))

        if not shared_ingredients:
            continue

        duplicates.append({
            "drug1": med_a.get("raw_name"),
            "drug2": med_b.get("raw_name"),
            "generic1": med_a.get("generic_name"),
            "generic2": med_b.get("generic_name"),
            "rxcui1": med_a.get("rxcui"),
            "rxcui2": med_b.get("rxcui"),
            "shared_ingredients": shared_ingredients,
            "reason": "same_active_ingredient",
            "severity": "high",
            "recommendation": (
                "Possible duplicate therapy detected. Review whether both "
                "medications are needed, especially if one is a brand name "
                "and the other is its generic equivalent."
            ),
        })

    return {
        "duplicate_therapy_count": len(duplicates),
        "duplicates": duplicates,
    }
