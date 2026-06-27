"""
Combination Pill Suggestions
Identifies separate medications that could be replaced by a single combination product.
"""

COMBINATION_OPPORTUNITIES = [
    {
        "ingredients": ["lisinopril", "hydrochlorothiazide"],
        "example_products": ["Zestoretic", "Prinzide"],
        "benefit": "Combines ACE inhibitor and thiazide diuretic into one daily tablet.",
    },
    {
        "ingredients": ["amlodipine", "benazepril"],
        "example_products": ["Lotrel"],
        "benefit": "Combines calcium channel blocker and ACE inhibitor into one tablet.",
    },
    {
        "ingredients": ["amlodipine", "valsartan"],
        "example_products": ["Exforge"],
        "benefit": "Combines calcium channel blocker and ARB into one tablet.",
    },
    {
        "ingredients": ["metformin", "sitagliptin"],
        "example_products": ["Janumet"],
        "benefit": "Combines metformin and DPP-4 inhibitor for type 2 diabetes.",
    },
    {
        "ingredients": ["metformin", "glipizide"],
        "example_products": ["Metaglip"],
        "benefit": "Combines metformin and sulfonylurea into one tablet.",
    },
    {
        "ingredients": ["metformin", "glimepiride"],
        "example_products": ["Duetact"],
        "benefit": "Combines metformin and sulfonylurea into one tablet.",
    },
    {
        "ingredients": ["metformin", "empagliflozin"],
        "example_products": ["Synjardy"],
        "benefit": "Combines metformin and SGLT2 inhibitor into one tablet.",
    },
    {
        "ingredients": ["carbidopa", "levodopa"],
        "example_products": ["Sinemet"],
        "benefit": "Standard Parkinson combination product.",
    },
    {
        "ingredients": ["trimethoprim", "sulfamethoxazole"],
        "example_products": ["Bactrim", "Septra"],
        "benefit": "Standard antibiotic combination product.",
    },
    {
        "ingredients": ["aspirin", "dipyridamole"],
        "example_products": ["Aggrenox"],
        "benefit": "Antiplatelet combination for stroke prevention.",
    },
]


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().lower()


def _ingredient_set(medications: list[dict]) -> set[str]:
    ingredients = set()

    for med in medications:
        if med.get("status") != "found":
            continue

        related = med.get("related", {})
        for item in related.get("IN", []):
            normalized = _normalize(item)
            if normalized:
                ingredients.add(normalized)

        fallback = _normalize(med.get("generic_name") or med.get("raw_name"))
        if fallback:
            ingredients.add(fallback)

    return ingredients


def _meds_for_ingredient(medications: list[dict], ingredient: str) -> list[str]:
    ingredient = _normalize(ingredient)
    matches = []

    for med in medications:
        if med.get("status") != "found":
            continue

        med_ingredients = {
            _normalize(item)
            for item in med.get("related", {}).get("IN", [])
            if item
        }
        fallback = _normalize(med.get("generic_name") or med.get("raw_name"))
        if fallback:
            med_ingredients.add(fallback)

        if ingredient in med_ingredients:
            matches.append(med.get("generic_name") or med.get("raw_name"))

    return sorted(set(matches))


def suggest_combination_pills(medications: list[dict]) -> dict:
    patient_ingredients = _ingredient_set(medications)
    suggestions = []

    for combo in COMBINATION_OPPORTUNITIES:
        required = {_normalize(item) for item in combo["ingredients"]}

        if not required.issubset(patient_ingredients):
            continue

        separate_meds = {
            ingredient: _meds_for_ingredient(medications, ingredient)
            for ingredient in combo["ingredients"]
        }

        suggestions.append({
            "ingredients": combo["ingredients"],
            "separate_medications": separate_meds,
            "example_products": combo["example_products"],
            "benefit": combo["benefit"],
            "pill_burden_reduction": len(combo["ingredients"]) - 1,
            "recommendation": (
                "Patient is taking separate medications that map to a common "
                f"combination product ({', '.join(combo['example_products'])}). "
                "Discuss with the prescriber whether a combination tablet is appropriate."
            ),
        })

    return {
        "combination_suggestion_count": len(suggestions),
        "suggestions": suggestions,
    }
