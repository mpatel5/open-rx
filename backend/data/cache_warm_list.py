"""Names used by scripts/warm_api_cache.py to pre-populate per-vendor API cache DBs."""

from backend.data.dose_rules_catalog import load_seed_ingredients

# High-frequency deprescribing / geriatric agents not already in dose seed list.
DEFAULT_HIGH_FREQUENCY_WARM_DRUGS = (
    "amitriptyline",
    "cyclobenzaprine",
    "diphenhydramine",
    "doxepin",
    "furosemide",
    "hydroxyzine",
    "lisinopril",
    "nortriptyline",
    "omeprazole",
    "pantoprazole",
    "tramadol",
    "trazodone",
    "warfarin",
)

# Common allergy strings resolved via RxNorm during allergy_conflicts.
DEFAULT_ALLERGY_WARM_TERMS = (
    "penicillin",
    "sulfa",
    "sulfonamide",
    "aspirin",
    "codeine",
    "morphine",
    "nsaid",
    "iodine",
    "latex",
)


def load_cache_warm_names(*, include_allergens: bool = True) -> list[str]:
    """Return deduplicated drug/allergen names for cache warming."""
    names: list[str] = list(load_seed_ingredients())
    names.extend(DEFAULT_HIGH_FREQUENCY_WARM_DRUGS)
    if include_allergens:
        names.extend(DEFAULT_ALLERGY_WARM_TERMS)

    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        cleaned = name.strip()
        key = cleaned.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result
