"""
Duplicate therapy detection utilities.

RxNorm ingredient identity and therapeutic-class overlap — reusable by Clinical
Intelligence and tests. Not a finding producer; callers attach family metadata.
"""

from __future__ import annotations

from itertools import combinations

from backend.services.normalization.rxnorm import _clean_lookup_name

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


def _normalize_text(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def normalize_ingredient(value: str | None) -> str:
    norm = _normalize_text(value)
    if not norm:
        return ""
    cleaned = _clean_lookup_name(norm).strip().lower()
    return cleaned or norm


def get_active_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])

    normalized = {
        normalize_ingredient(item)
        for item in ingredients
        if item
    }

    if normalized:
        return normalized

    fallback = normalize_ingredient(med.get("generic_name") or med.get("raw_name"))
    return {fallback} if fallback else set()


def therapeutic_class_keys(med: dict) -> set[str]:
    concepts = med.get("related_concepts") or med.get("drug_classes") or []
    class_text = " ".join(_normalize_text(item) for item in concepts if item)
    if not class_text:
        return set()

    keys: set[str] = set()
    for class_key, patterns in DUPLICATE_THERAPY_CLASS_PATTERNS.items():
        if any(pattern in class_text for pattern in patterns):
            keys.add(class_key)
    return keys


def detect_duplicate_therapy(medications: list[dict]) -> dict:
    """Return duplicate therapy pairs without finding-family metadata."""
    duplicates = []

    for med_a, med_b in combinations(medications, 2):
        if med_a.get("status") != "found" or med_b.get("status") != "found":
            continue

        ingredients_a = get_active_ingredients(med_a)
        ingredients_b = get_active_ingredients(med_b)

        shared_ingredients = sorted(ingredients_a.intersection(ingredients_b))
        shared_classes = sorted(
            therapeutic_class_keys(med_a).intersection(therapeutic_class_keys(med_b)),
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
            drug1 = med_a.get("raw_name") or med_a.get("generic_name") or "Medication A"
            drug2 = med_b.get("raw_name") or med_b.get("generic_name") or "Medication B"
            if shared_classes[0] == "statin":
                recommendation = (
                    "Duplicate HMG-CoA reductase inhibitor therapy detected. "
                    f"Concurrent {drug1} and {drug2} is rarely indicated. "
                    "Verify whether one medication should be discontinued and continue "
                    "a single evidence-based statin at an appropriate intensity."
                )
                clinical_effect = (
                    "Two statins increase myopathy and rhabdomyolysis risk without "
                    "proven additive LDL benefit."
                )
            else:
                recommendation = (
                    f"Possible duplicate {class_label} therapy detected. "
                    "Review whether both medications in the same therapeutic "
                    "class are needed."
                )
                clinical_effect = None

        entry = {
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
        }
        if shared_classes and shared_classes[0] == "statin":
            entry["clinical_effect"] = clinical_effect
            entry["pair_label"] = f"{entry['drug1']} + {entry['drug2']}"
            entry["finding_type"] = "duplicate_therapy"
        duplicates.append(entry)

    return {
        "duplicate_therapy_count": len(duplicates),
        "duplicates": duplicates,
    }
