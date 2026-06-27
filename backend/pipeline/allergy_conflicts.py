"""
Allergy Conflict Detection
Matches documented allergies against active ingredients and drug classes.
"""

# Allergen label -> ingredient names that commonly cross-react
ALLERGEN_INGREDIENT_MAP = {
    "penicillin": {
        "penicillin", "penicillin g", "penicillin v",
        "amoxicillin", "ampicillin", "piperacillin",
        "nafcillin", "oxacillin", "dicloxacillin",
    },
    "pcn": {
        "penicillin", "amoxicillin", "ampicillin", "piperacillin",
    },
    "cephalosporin": {
        "cephalexin", "cefazolin", "ceftriaxone", "cefuroxime",
        "cefdinir", "cefpodoxime",
    },
    "sulfa": {
        "sulfamethoxazole", "sulfasalazine", "sulfadiazine",
        "sulfisoxazole", "hydrochlorothiazide", "furosemide",
        "sumatriptan", "celecoxib",
    },
    "sulfonamide": {
        "sulfamethoxazole", "sulfasalazine", "hydrochlorothiazide",
    },
    "aspirin": {"aspirin", "salicylate"},
    "nsaid": {
        "ibuprofen", "naproxen", "ketorolac", "indomethacin",
        "meloxicam", "diclofenac", "aspirin",
    },
    "codeine": {"codeine", "morphine", "hydrocodone", "oxycodone"},
    "latex": set(),
    "iodine": {"iodine", "povidone-iodine", "amiodarone"},
    "shellfish": set(),
}


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _get_ingredients(med: dict) -> set[str]:
    related = med.get("related", {})
    ingredients = related.get("IN", [])

    normalized = {_normalize(item) for item in ingredients if item}

    if normalized:
        return normalized

    fallback = _normalize(med.get("generic_name") or med.get("raw_name"))
    return {fallback} if fallback else set()


def _expand_allergen(allergy: str) -> set[str]:
    allergy = _normalize(allergy)
    if not allergy:
        return set()

    expanded = {allergy}

    for key, ingredients in ALLERGEN_INGREDIENT_MAP.items():
        if key in allergy or allergy in key:
            expanded.update(ingredients)

    reaction_suffixes = [" rash", " hives", " anaphylaxis", " swelling", " itching"]
    for suffix in reaction_suffixes:
        if allergy.endswith(suffix):
            expanded.add(allergy.replace(suffix, "").strip())

    return expanded


def _match_allergy_to_ingredient(allergy_terms: set[str], ingredient: str) -> str | None:
    ingredient = _normalize(ingredient)

    for term in allergy_terms:
        if not term:
            continue
        if term == ingredient or term in ingredient or ingredient in term:
            return term

    return None


def check_allergy_conflicts(medications: list[dict], allergies: list[str]) -> dict:
    if not allergies:
        return {
            "allergy_conflict_count": 0,
            "conflicts": [],
            "note": "No allergies documented in upload.",
        }

    conflicts = []
    seen = set()

    for allergy in allergies:
        allergy_terms = _expand_allergen(allergy)

        for med in medications:
            if med.get("status") != "found":
                continue

            drug_name = med.get("generic_name") or med.get("raw_name")
            ingredients = _get_ingredients(med)

            for ingredient in ingredients:
                matched_term = _match_allergy_to_ingredient(allergy_terms, ingredient)
                if not matched_term:
                    continue

                key = (allergy.lower(), ingredient, med.get("rxcui"))
                if key in seen:
                    continue
                seen.add(key)

                conflicts.append({
                    "allergy": allergy,
                    "medication": drug_name,
                    "raw_name": med.get("raw_name"),
                    "rxcui": med.get("rxcui"),
                    "matched_ingredient": ingredient,
                    "matched_allergen_term": matched_term,
                    "severity": "high",
                    "recommendation": (
                        f"Patient reports allergy to '{allergy}'. "
                        f"Review use of {drug_name} because it contains {ingredient}."
                    ),
                })

    return {
        "allergy_conflict_count": len(conflicts),
        "conflicts": conflicts,
    }
