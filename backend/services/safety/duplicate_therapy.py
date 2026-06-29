"""
Duplicate Therapy Detection
Flags separate prescriptions that share the same active ingredient
or the same therapeutic drug class (e.g. two statins).
"""

from __future__ import annotations

from itertools import combinations

from backend.services.normalization.rxnorm import _clean_lookup_name


def _normalize_text(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _normalize_ingredient(value: str | None) -> str:
    norm = _normalize_text(value)
    if not norm:
        return ""
    cleaned = _clean_lookup_name(norm).strip().lower()
    return cleaned or norm


DUPLICATE_THERAPY_CLASS_PATTERNS = {
    "statin": ("statin", "hmg-coa", "hydroxymethylglutaryl-coa"),
    "ace_inhibitor": ("ace inhibitor",),
    "arb": ("angiotensin ii receptor",),
    "beta_blocker": ("beta-adrenergic", "beta blocker"),
    "thiazide": ("thiazide",),
    "loop_diuretic": ("loop diuretic",),
    "biguanide": ("biguanide",),
    "ppi": ("proton pump inhibitor",),
    "ccb": ("calcium channel blocker",),
}


def _get_active_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])

    normalized = {
        _normalize_ingredient(item)
        for item in ingredients
        if item
    }

    if normalized:
        return normalized

    fallback = _normalize_ingredient(med.get("generic_name") or med.get("raw_name"))
    return {fallback} if fallback else set()


def _therapeutic_class_keys(med: dict) -> set[str]:
    concepts = med.get("related_concepts") or med.get("drug_classes") or []
    class_text = " ".join(_normalize_text(item) for item in concepts if item)
    if not class_text:
        return set()

    keys: set[str] = set()
    for class_key, patterns in DUPLICATE_THERAPY_CLASS_PATTERNS.items():
        if any(pattern in class_text for pattern in patterns):
            keys.add(class_key)
    return keys


def check_duplicate_therapy(medications: list[dict]) -> dict:
    duplicates = []

    for med_a, med_b in combinations(medications, 2):
        if med_a.get("status") != "found" or med_b.get("status") != "found":
            continue

        ingredients_a = _get_active_ingredients(med_a)
        ingredients_b = _get_active_ingredients(med_b)

        shared_ingredients = sorted(ingredients_a.intersection(ingredients_b))
        shared_classes = sorted(
            _therapeutic_class_keys(med_a).intersection(_therapeutic_class_keys(med_b)),
        )

        if not shared_ingredients and not shared_classes:
            continue

        if shared_ingredients:
            reason = "same_active_ingredient"
            recommendation = (
                "Possible duplicate therapy detected. Review whether both "
                "medications are needed, especially if one is a brand name "
                "and the other is its generic equivalent."
            )
        else:
            reason = "same_therapeutic_class"
            class_label = shared_classes[0].replace("_", " ")
            recommendation = (
                f"Possible duplicate {class_label} therapy detected. "
                "Review whether both medications in the same therapeutic "
                "class are needed."
            )

        duplicates.append({
            "drug1": med_a.get("raw_name"),
            "drug2": med_b.get("raw_name"),
            "generic1": med_a.get("generic_name"),
            "generic2": med_b.get("generic_name"),
            "rxcui1": med_a.get("rxcui"),
            "rxcui2": med_b.get("rxcui"),
            "shared_ingredients": shared_ingredients,
            "shared_therapeutic_classes": shared_classes,
            "reason": reason,
            "severity": "high",
            "recommendation": recommendation,
        })

    return {
        "duplicate_therapy_count": len(duplicates),
        "duplicates": duplicates,
    }
