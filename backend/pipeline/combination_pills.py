"""
Combination Pill Suggestions

Three discovery paths:

  1. Curated catalog — high-value marketed combinations with example brand names
  2. Dynamic RxNorm discovery — pair queries for separate pills, filtered by
     therapeutic class to avoid analgesic mashups
  3. RxNorm graph traversal — MIN/SCD/SBD concepts with 3+ ingredients drawn
     from separate medication rows
"""

from itertools import combinations
import re

from backend.pipeline.normalize import lookup_drug_name

# Ingredients commonly taken PRN that should not produce dynamic combo suggestions.
PRN_ANALGESIC_INGREDIENTS = {
    "acetaminophen", "aspirin", "ibuprofen", "naproxen", "ketorolac",
    "indomethacin", "meloxicam", "diclofenac",
}

# Symptomatic OTC agents that create low-value dynamic pairs with analgesics.
SYMPTOMATIC_OTC_INGREDIENTS = {
    "omeprazole", "famotidine", "calcium carbonate", "diphenhydramine",
}

MAX_DYNAMIC_PAIR_LOOKUPS = 45
MAX_GRAPH_INGREDIENT_SEEDS = 12
MAX_MULTI_INGREDIENT_SUGGESTIONS = 8

# Curated catalog: common real-world combinations with friendly brand examples.
COMBINATION_CATALOG = [
    {"ingredients": ["lisinopril", "hydrochlorothiazide"], "brands": ["Zestoretic", "Prinzide"], "benefit": "ACE inhibitor + thiazide diuretic."},
    {"ingredients": ["enalapril", "hydrochlorothiazide"], "brands": ["Vaseretic"], "benefit": "ACE inhibitor + thiazide diuretic."},
    {"ingredients": ["losartan", "hydrochlorothiazide"], "brands": ["Hyzaar"], "benefit": "ARB + thiazide diuretic."},
    {"ingredients": ["valsartan", "hydrochlorothiazide"], "brands": ["Diovan HCT"], "benefit": "ARB + thiazide diuretic."},
    {"ingredients": ["olmesartan", "hydrochlorothiazide"], "brands": ["Benicar HCT"], "benefit": "ARB + thiazide diuretic."},
    {"ingredients": ["telmisartan", "hydrochlorothiazide"], "brands": ["Micardis HCT"], "benefit": "ARB + thiazide diuretic."},
    {"ingredients": ["amlodipine", "benazepril"], "brands": ["Lotrel"], "benefit": "Calcium channel blocker + ACE inhibitor."},
    {"ingredients": ["amlodipine", "valsartan"], "brands": ["Exforge"], "benefit": "Calcium channel blocker + ARB."},
    {"ingredients": ["amlodipine", "olmesartan"], "brands": ["Azor"], "benefit": "Calcium channel blocker + ARB."},
    {"ingredients": ["amlodipine", "atorvastatin"], "brands": ["Caduet"], "benefit": "Calcium channel blocker + statin."},
    {"ingredients": ["metformin", "sitagliptin"], "brands": ["Janumet"], "benefit": "Metformin + DPP-4 inhibitor."},
    {"ingredients": ["metformin", "glipizide"], "brands": ["Metaglip"], "benefit": "Metformin + sulfonylurea."},
    {"ingredients": ["metformin", "glimepiride"], "brands": ["Duetact"], "benefit": "Metformin + sulfonylurea."},
    {"ingredients": ["metformin", "empagliflozin"], "brands": ["Synjardy"], "benefit": "Metformin + SGLT2 inhibitor."},
    {"ingredients": ["metformin", "dapagliflozin"], "brands": ["Xigduo XR"], "benefit": "Metformin + SGLT2 inhibitor."},
    {"ingredients": ["metformin", "canagliflozin"], "brands": ["Invokamet"], "benefit": "Metformin + SGLT2 inhibitor."},
    {"ingredients": ["metformin", "linagliptin"], "brands": ["Jentadueto"], "benefit": "Metformin + DPP-4 inhibitor."},
    {"ingredients": ["metformin", "saxagliptin"], "brands": ["Kombiglyze XR"], "benefit": "Metformin + DPP-4 inhibitor."},
    {"ingredients": ["sitagliptin", "simvastatin"], "brands": ["Juvisync"], "benefit": "DPP-4 inhibitor + statin."},
    {"ingredients": ["carbidopa", "levodopa"], "brands": ["Sinemet"], "benefit": "Parkinson combination product."},
    {"ingredients": ["trimethoprim", "sulfamethoxazole"], "brands": ["Bactrim", "Septra"], "benefit": "Antibiotic combination."},
    {"ingredients": ["aspirin", "dipyridamole"], "brands": ["Aggrenox"], "benefit": "Antiplatelet combination."},
    {"ingredients": ["aspirin", "butalbital", "caffeine"], "brands": ["Fiorinal"], "benefit": "Analgesic/barbiturate combination."},
    {"ingredients": ["acetaminophen", "hydrocodone"], "brands": ["Norco", "Vicodin"], "benefit": "Opioid analgesic combination."},
    {"ingredients": ["acetaminophen", "oxycodone"], "brands": ["Percocet"], "benefit": "Opioid analgesic combination."},
    {"ingredients": ["acetaminophen", "tramadol"], "brands": ["Ultracet"], "benefit": "Opioid analgesic combination."},
    {"ingredients": ["amoxicillin", "clavulanate"], "brands": ["Augmentin"], "benefit": "Beta-lactam + beta-lactamase inhibitor."},
    {"ingredients": ["ampicillin", "sulbactam"], "brands": ["Unasyn"], "benefit": "Beta-lactam + beta-lactamase inhibitor."},
    {"ingredients": ["piperacillin", "tazobactam"], "brands": ["Zosyn"], "benefit": "Beta-lactam + beta-lactamase inhibitor."},
    {"ingredients": ["estrogen", "progesterone"], "brands": ["Prempro"], "benefit": "Hormone replacement combination."},
    {"ingredients": ["albuterol", "ipratropium"], "brands": ["Combivent"], "benefit": "Bronchodilator combination inhaler."},
    {"ingredients": ["fluticasone", "salmeterol"], "brands": ["Advair"], "benefit": "ICS + LABA inhaler."},
    {"ingredients": ["budesonide", "formoterol"], "brands": ["Symbicort"], "benefit": "ICS + LABA inhaler."},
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

        for item in med.get("related", {}).get("IN", []):
            if item:
                ingredients.add(_normalize(item))

        fallback = _normalize(med.get("generic_name") or med.get("raw_name"))
        if fallback:
            ingredients.add(fallback)

    return ingredients


def _ingredient_to_meds(medications: list[dict]) -> dict[str, list[str]]:
    """Map each ingredient to the separate medication rows that contain it."""
    mapping: dict[str, list[str]] = {}

    for med in medications:
        if med.get("status") != "found":
            continue

        drug_name = med.get("generic_name") or med.get("raw_name")
        med_ings = set(_get_med_ingredients(med))

        for ingredient in med_ings:
            mapping.setdefault(ingredient, [])
            if drug_name not in mapping[ingredient]:
                mapping[ingredient].append(drug_name)

    return mapping


def _get_med_ingredients(med: dict) -> set[str]:
    ingredients = {
        _normalize(item)
        for item in med.get("related", {}).get("IN", [])
        if item
    }
    fallback = _normalize(med.get("generic_name") or med.get("raw_name"))
    if fallback:
        ingredients.add(fallback)
    return ingredients


def _separate_ingredient_pairs(medications: list[dict]) -> list[tuple[str, str]]:
    """
    Ingredient pairs where each ingredient comes from a different medication row.
    These are the pairs that could theoretically be merged into one tablet.
    """
    ingredient_meds = _ingredient_to_meds(medications)
    pairs = []

    for ing_a, ing_b in combinations(sorted(ingredient_meds.keys()), 2):
        meds_a = set(ingredient_meds[ing_a])
        meds_b = set(ingredient_meds[ing_b])
        if meds_a.isdisjoint(meds_b):
            pairs.append((ing_a, ing_b))

    return pairs


def _classes_for_ingredient(medications: list[dict], ingredient: str) -> set[str]:
    ingredient = _normalize(ingredient)
    classes = set()

    for med in medications:
        if med.get("status") != "found":
            continue
        if ingredient not in _get_med_ingredients(med):
            continue

        for item in med.get("related_concepts") or med.get("drug_classes") or []:
            if item:
                classes.add(_normalize(item))

    return classes


def _passes_therapeutic_combo_filter(
    ingredients: list[str],
    medications: list[dict],
) -> bool:
    """
    Filter out low-value dynamic combinations such as PRN analgesic mashups
    (e.g. acetaminophen + ibuprofen) unless they appear in the curated catalog.
    """
    normalized = [_normalize(item) for item in ingredients]

    analgesic_count = sum(1 for item in normalized if item in PRN_ANALGESIC_INGREDIENTS)
    if analgesic_count >= 2:
        return False

    if len(normalized) == 2:
        ing_a, ing_b = normalized
        if ing_a in PRN_ANALGESIC_INGREDIENTS and ing_b in PRN_ANALGESIC_INGREDIENTS:
            return False
        if (
            (ing_a in PRN_ANALGESIC_INGREDIENTS and ing_b in SYMPTOMATIC_OTC_INGREDIENTS)
            or (ing_b in PRN_ANALGESIC_INGREDIENTS and ing_a in SYMPTOMATIC_OTC_INGREDIENTS)
        ):
            return False

    # Reject if every ingredient maps only to analgesic / antipyretic classes.
    chronic_classes = 0
    for ingredient in normalized:
        classes = _classes_for_ingredient(medications, ingredient)
        class_blob = " ".join(classes)
        if any(term in class_blob for term in (
            "analgesic", "antipyretic", "nonsteroidal anti-inflammatory"
        )):
            continue
        chronic_classes += 1

    if chronic_classes == 0 and analgesic_count >= 1:
        return False

    return True


def _discover_rxnorm_graph_combinations(
    medications: list[dict],
    patient_ingredients: set[str],
    ingredient_meds: dict[str, list[str]],
    seen_ingredient_sets: set[frozenset[str]],
) -> list[dict]:
    """
    Traverse RxNorm related concepts from each patient ingredient and surface
    products that combine 3+ active ingredients already present as separate pills.
    """
    from backend.pipeline.normalize import get_allrelated_concepts

    suggestions = []
    ing_to_rxcui: dict[str, str] = {}

    for med in medications:
        if med.get("status") != "found":
            continue
        for ingredient in _get_med_ingredients(med):
            ing_to_rxcui[ingredient] = med.get("rxcui")

    product_cache: dict[str, set[str]] = {}

    for seed in sorted(ing_to_rxcui.keys())[:MAX_GRAPH_INGREDIENT_SEEDS]:
        for concept in get_allrelated_concepts(ing_to_rxcui[seed]):
            product_rxcui = concept.get("rxcui")
            name = _normalize(concept.get("name") or "")
            tty = (concept.get("tty") or "").upper()

            if not product_rxcui or tty not in {"MIN", "SCD", "SBD"}:
                continue

            # Prefer parsing combo names before extra RxNorm ingredient calls.
            if product_rxcui in product_cache:
                product_ings = product_cache[product_rxcui]
            else:
                product_ings = set(_split_combo_name(name))
                if len(product_ings) < 3:
                    from backend.pipeline.normalize import get_ingredients_for_rxcui
                    product_ings = get_ingredients_for_rxcui(product_rxcui)
                product_cache[product_rxcui] = product_ings
            if len(product_ings) < 3:
                continue
            if not product_ings.issubset(patient_ingredients):
                continue

            separate_med_names = {
                med_name
                for ingredient in product_ings
                for med_name in ingredient_meds.get(ingredient, [])
            }
            if len(separate_med_names) < 3:
                continue

            ingredient_key = frozenset(product_ings)
            if ingredient_key in seen_ingredient_sets:
                continue

            ingredients = sorted(product_ings)
            if not _passes_therapeutic_combo_filter(ingredients, medications):
                continue

            seen_ingredient_sets.add(ingredient_key)
            suggestions.append(_build_suggestion(
                ingredients=ingredients,
                separate_medications=_separate_meds_for_ingredients(medications, ingredients),
                rxnorm_matches=[{
                    "query_name": concept.get("name"),
                    "rxcui": product_rxcui,
                    "name": concept.get("name"),
                    "term_type": concept.get("tty"),
                    "ingredients": ingredients,
                    "brand_names": [],
                    "clinical_forms": [],
                }],
                source="rxnorm_graph",
            ))

            if len(suggestions) >= MAX_MULTI_INGREDIENT_SUGGESTIONS:
                return suggestions

    return suggestions


def _combination_search_names(ingredients: list[str], brands: list[str] | None = None) -> list[str]:
    brands = brands or []
    names = list(brands)
    names.extend([
        " / ".join(ingredients),
        " / ".join(reversed(ingredients)),
        " and ".join(ingredients),
    ])

    seen = set()
    unique = []
    for name in names:
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(name)

    return unique


def _rxnorm_product_ingredients(result: dict) -> set[str]:
    ingredients = {
        _normalize(item)
        for item in result.get("related", {}).get("IN", [])
        if item
    }

    generic = _normalize(result.get("generic_name"))
    if generic:
        ingredients.add(generic)

    # Some combo concepts encode both ingredients in the product name string.
    name = _normalize(result.get("generic_name") or result.get("raw_name"))
    for token in _split_combo_name(name):
        ingredients.add(token)

    return {item for item in ingredients if item}


def _split_combo_name(name: str) -> list[str]:
    parts = re.split(r"\s*(?:/| and | with |\+)\s*", name)
    return [_normalize(part) for part in parts if part and len(part) > 2]


def _is_strong_combination_match(result: dict, required: set[str]) -> bool:
    """
    Require evidence that RxNorm returned a true multi-ingredient product,
    not a loose partial match on a single-ingredient concept.
    """
    product_ings = _rxnorm_product_ingredients(result)
    if len(required.intersection(product_ings)) < 2:
        return False

    tty = (result.get("term_type") or "").upper()
    if tty in {"MIN", "SCD", "SBD"}:
        return True

    related_in = result.get("related", {}).get("IN", [])
    if len(related_in) >= 2:
        return True

    name = _normalize(result.get("generic_name") or result.get("raw_name"))
    if any(sep in name for sep in ("/", " and ", " with ")):
        return True

    return False


def _lookup_combination_rxnorm(
    ingredients: list[str],
    brands: list[str] | None = None,
    *,
    require_strong_match: bool = False,
) -> list[dict]:
    required = {_normalize(item) for item in ingredients}
    matches = []
    seen_rxcui = set()

    for result in [
        lookup_drug_name(name, log_label="combo RxNorm")
        for name in _combination_search_names(ingredients, brands)
    ]:
        if result.get("status") != "found":
            continue

        if require_strong_match and not _is_strong_combination_match(result, required):
            continue
        elif not require_strong_match and len(_rxnorm_product_ingredients(result).intersection(required)) < 2:
            continue

        rxcui = result.get("rxcui")
        if rxcui in seen_rxcui:
            continue
        seen_rxcui.add(rxcui)

        product_ings = _rxnorm_product_ingredients(result)
        matches.append({
            "query_name": result.get("raw_name"),
            "rxcui": rxcui,
            "name": result.get("generic_name"),
            "term_type": result.get("term_type"),
            "ingredients": sorted(product_ings),
            "brand_names": result.get("related", {}).get("BN", [])[:5],
            "clinical_forms": result.get("related", {}).get("SCD", [])[:3],
        })

    return matches


def _catalog_by_ingredients() -> dict[frozenset[str], dict]:
    return {
        frozenset(_normalize(i) for i in entry["ingredients"]): entry
        for entry in COMBINATION_CATALOG
    }


def _build_suggestion(
    ingredients: list[str],
    separate_medications: dict[str, list[str]],
    rxnorm_matches: list[dict],
    source: str,
    brands: list[str] | None = None,
    benefit: str | None = None,
) -> dict:
    brands = brands or []
    brand_text = ", ".join(brands) if brands else "a combination product"

    return {
        "ingredients": ingredients,
        "separate_medications": separate_medications,
        "example_products": brands,
        "benefit": benefit or "May reduce pill burden by combining separate tablets.",
        "pill_burden_reduction": len(ingredients) - 1,
        "rxnorm_matches": rxnorm_matches,
        "rxnorm_match_count": len(rxnorm_matches),
        "discovery_source": source,
        "recommendation": (
            "Patient is taking separate medications that may map to "
            f"{brand_text}. Discuss with the prescriber whether a combination tablet is appropriate."
        ),
    }


def _separate_meds_for_ingredients(
    medications: list[dict],
    ingredients: list[str],
) -> dict[str, list[str]]:
    mapping = _ingredient_to_meds(medications)
    return {ingredient: mapping.get(_normalize(ingredient), []) for ingredient in ingredients}


def suggest_combination_pills(medications: list[dict]) -> dict:
    patient_ingredients = _ingredient_set(medications)
    catalog = _catalog_by_ingredients()
    suggestions = []
    seen_ingredient_sets = set()

    # ── Path 1: curated catalog matches ───────────────────────────────────────
    for ingredient_key, entry in catalog.items():
        if not ingredient_key.issubset(patient_ingredients):
            continue

        ingredients = sorted(ingredient_key)
        seen_ingredient_sets.add(frozenset(ingredients))

        rxnorm_matches = _lookup_combination_rxnorm(ingredients, entry.get("brands"))
        suggestions.append(_build_suggestion(
            ingredients=ingredients,
            separate_medications=_separate_meds_for_ingredients(medications, ingredients),
            rxnorm_matches=rxnorm_matches,
            source="curated_catalog",
            brands=entry.get("brands"),
            benefit=entry.get("benefit"),
        ))

    # ── Path 2: dynamic RxNorm discovery for separate-ingredient pairs ────────
    dynamic_pairs = _separate_ingredient_pairs(medications)
    lookups = 0

    for ing_a, ing_b in dynamic_pairs:
        if lookups >= MAX_DYNAMIC_PAIR_LOOKUPS:
            break

        ingredient_key = frozenset([ing_a, ing_b])
        if ingredient_key in seen_ingredient_sets:
            continue

        ingredients = sorted([ing_a, ing_b])
        if not _passes_therapeutic_combo_filter(ingredients, medications):
            continue

        lookups += 1

        # Dynamic hits require stricter RxNorm validation than curated catalog entries.
        strong_matches = _lookup_combination_rxnorm(
            ingredients,
            require_strong_match=True,
        )
        if not strong_matches:
            continue

        seen_ingredient_sets.add(ingredient_key)

        catalog_entry = catalog.get(ingredient_key, {})
        suggestions.append(_build_suggestion(
            ingredients=ingredients,
            separate_medications=_separate_meds_for_ingredients(medications, ingredients),
            rxnorm_matches=strong_matches,
            source="rxnorm_discovery",
            brands=catalog_entry.get("brands"),
            benefit=catalog_entry.get("benefit"),
        ))

    # ── Path 3: RxNorm graph traversal for 3+ ingredient products ───────────
    graph_suggestions = _discover_rxnorm_graph_combinations(
        medications,
        patient_ingredients,
        _ingredient_to_meds(medications),
        seen_ingredient_sets,
    )
    suggestions.extend(graph_suggestions)

    return {
        "combination_suggestion_count": len(suggestions),
        "dynamic_pairs_evaluated": min(len(dynamic_pairs), MAX_DYNAMIC_PAIR_LOOKUPS),
        "graph_suggestions": len(graph_suggestions),
        "suggestions": suggestions,
        "coverage_note": (
            "Suggestions come from a curated catalog, dynamic RxNorm pair discovery "
            f"(up to {MAX_DYNAMIC_PAIR_LOOKUPS} pairs), and RxNorm graph traversal for "
            f"multi-ingredient products (3+ ingredients, up to {MAX_MULTI_INGREDIENT_SUGGESTIONS}). "
            "Dynamic pairs are filtered to avoid analgesic/OTC mashups."
        ),
    }
