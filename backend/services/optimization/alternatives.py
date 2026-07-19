"""
OpenRx Module: Combination Pill Alternatives

HARDCODED
----------
• RxClass keyword filters (PRN analgesic, symptomatic OTC) via engine_defaults
• MAX_* lookup limits and therapeutic-combo filter heuristics

DYNAMIC
-------
• RxNorm pair/graph discovery and combination product lookup
"""

from __future__ import annotations

from itertools import combinations
import re

from backend.engine_defaults import rxclass_keyword_group
from backend.services.normalization.matcher import class_keyword_match, med_classes
from backend.services.normalization.rxnorm import lookup_drug_names

PRN_ANALGESIC_CLASS_KEYWORDS = rxclass_keyword_group("prn_analgesic_filter")
SYMPTOMATIC_OTC_CLASS_KEYWORDS = rxclass_keyword_group("symptomatic_otc_filter")

MAX_DYNAMIC_PAIR_LOOKUPS = 45
MAX_GRAPH_INGREDIENT_SEEDS = 12
MAX_MULTI_INGREDIENT_SUGGESTIONS = 8


def _match_rxclass_seed(medications: list[dict], seed: dict) -> list[dict] | None:
    """Return one med per required RxClass group on separate medication rows."""
    groups = seed.get("required_rxclass_groups") or []
    matched: list[dict] = []
    used_ids: set[int] = set()

    for group in groups:
        hit = None
        for med in medications:
            if med.get("status") != "found" or id(med) in used_ids:
                continue
            if class_keyword_match(med_classes(med), group):
                hit = med
                break
        if not hit:
            return None
        matched.append(hit)
        used_ids.add(id(hit))
    return matched


def _ingredients_from_meds(meds: list[dict]) -> list[str]:
    ingredients: set[str] = set()
    for med in meds:
        ingredients.update(_get_med_ingredients(med))
    return sorted(ingredients)


def _seed_lookup_key(seed: dict, ingredients: list[str]) -> frozenset[str]:
    return frozenset(_normalize(i) for i in ingredients)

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
    for item in med.get("ingredients") or []:
        if item:
            ingredients.add(_normalize(item))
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


def _build_ingredient_classes(medications: list[dict]) -> dict[str, set[str]]:
    classes: dict[str, set[str]] = {}
    for med in medications:
        if med.get("status") != "found":
            continue
        for ingredient in _get_med_ingredients(med):
            if ingredient not in classes:
                classes[ingredient] = _classes_for_ingredient(medications, ingredient)
    return classes


def _ingredient_has_rxclass(
    medications: list[dict],
    ingredient: str,
    keywords: list[str],
    ingredient_classes: dict[str, set[str]] | None = None,
) -> bool:
    ingredient = _normalize(ingredient)
    classes = (ingredient_classes or {}).get(ingredient)
    if classes is None:
        classes = _classes_for_ingredient(medications, ingredient)
    return class_keyword_match(classes, keywords)


def _has_chronic_signal(
    ingredient: str,
    ingredient_classes: dict[str, set[str]],
) -> bool:
    classes = ingredient_classes.get(_normalize(ingredient), set())
    class_blob = " ".join(classes).lower()
    if not class_blob:
        return False
    if any(term in class_blob for term in (
        "analgesic", "antipyretic", "nonsteroidal anti-inflammatory",
        "antihistamine", "decongestant", "symptomatic",
    )):
        return False
    return True


def _passes_therapeutic_combo_filter(
    ingredients: list[str],
    medications: list[dict],
    ingredient_classes: dict[str, set[str]] | None = None,
) -> bool:
    """
    Filter out low-value dynamic combinations such as PRN analgesic mashups
    (e.g. acetaminophen + ibuprofen) unless they appear in the curated catalog.
    """
    analgesic_count = sum(
        1 for item in ingredients
        if _ingredient_has_rxclass(
            medications, item, PRN_ANALGESIC_CLASS_KEYWORDS, ingredient_classes,
        )
    )
    if analgesic_count >= 2:
        return False

    if len(ingredients) == 2:
        ing_a, ing_b = ingredients
        if (
            _ingredient_has_rxclass(
                medications, ing_a, PRN_ANALGESIC_CLASS_KEYWORDS, ingredient_classes,
            )
            and _ingredient_has_rxclass(
                medications, ing_b, PRN_ANALGESIC_CLASS_KEYWORDS, ingredient_classes,
            )
        ):
            return False
        if (
            (
                _ingredient_has_rxclass(
                    medications, ing_a, PRN_ANALGESIC_CLASS_KEYWORDS, ingredient_classes,
                )
                and _ingredient_has_rxclass(
                    medications, ing_b, SYMPTOMATIC_OTC_CLASS_KEYWORDS, ingredient_classes,
                )
            )
            or (
                _ingredient_has_rxclass(
                    medications, ing_b, PRN_ANALGESIC_CLASS_KEYWORDS, ingredient_classes,
                )
                and _ingredient_has_rxclass(
                    medications, ing_a, SYMPTOMATIC_OTC_CLASS_KEYWORDS, ingredient_classes,
                )
            )
        ):
            return False

    if ingredient_classes is None:
        ingredient_classes = _build_ingredient_classes(medications)

    normalized = [_normalize(item) for item in ingredients]
    chronic_classes = 0
    for ingredient in normalized:
        classes = ingredient_classes.get(ingredient, set())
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
    ingredient_classes: dict[str, set[str]] | None = None,
) -> list[dict]:
    """
    Traverse RxNorm related concepts from each patient ingredient and surface
    products that combine 3+ active ingredients already present as separate pills.
    """
    from backend.services.normalization.rxnorm import get_allrelated_concepts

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
                    from backend.services.normalization.rxnorm import get_ingredients_for_rxcui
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
            if not _passes_therapeutic_combo_filter(
                ingredients, medications, ingredient_classes,
            ):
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

    # Catalog / RxNorm often use HCTZ instead of hydrochlorothiazide.
    alias_map = {
        "hydrochlorothiazide": "hctz",
        "hctz": "hydrochlorothiazide",
    }
    expanded = [list(ingredients)]
    aliased = [alias_map.get(_normalize(i), i) for i in ingredients]
    if aliased != list(ingredients):
        expanded.append(aliased)

    for ing_list in expanded:
        names.extend([
            " / ".join(ing_list),
            " / ".join(reversed(ing_list)),
            " and ".join(ing_list),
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
    # HCTZ ↔ hydrochlorothiazide for ingredient intersection checks.
    alias_map = {
        "hctz": "hydrochlorothiazide",
        "hydrochlorothiazide": "hydrochlorothiazide",
    }

    def _canon(value: str) -> str:
        token = _normalize(value)
        return alias_map.get(token, token)

    required_canon = {_canon(item) for item in required}
    product_ings = {_canon(item) for item in _rxnorm_product_ingredients(result)}
    if len(required_canon.intersection(product_ings)) < 2:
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

    for result in lookup_drug_names(
        _combination_search_names(ingredients, brands),
        full_metadata=False,
    ):
        if result.get("status") != "found":
            continue

        if require_strong_match and not _is_strong_combination_match(result, required):
            continue
        elif not require_strong_match:
            alias_map = {"hctz": "hydrochlorothiazide"}
            product_canon = {
                alias_map.get(_normalize(i), _normalize(i))
                for i in _rxnorm_product_ingredients(result)
            }
            required_canon = {
                alias_map.get(_normalize(i), _normalize(i)) for i in required
            }
            if len(product_canon.intersection(required_canon)) < 2:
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


def _seed_catalog_entry(seed: dict, ingredients: list[str]) -> dict:
    return {
        "seed_id": seed.get("seed_id"),
        "ingredients": ingredients,
        "brands": seed.get("brand_hints") or [],
        "benefit": seed.get("benefit"),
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
    ingredient_classes = _build_ingredient_classes(medications)
    seeds: list[dict] = []
    seed_catalog: dict[frozenset[str], dict] = {}
    suggestions = []
    seen_ingredient_sets = set()

    # ── Path 1: RxClass seed patterns + RxNorm product lookup ───────────────
    for seed in seeds:
        matched_meds = _match_rxclass_seed(medications, seed)
        if not matched_meds:
            continue

        ingredients = _ingredients_from_meds(matched_meds)
        ingredient_key = _seed_lookup_key(seed, ingredients)
        if not ingredient_key or ingredient_key in seen_ingredient_sets:
            continue

        seen_ingredient_sets.add(ingredient_key)
        entry = _seed_catalog_entry(seed, ingredients)
        seed_catalog[ingredient_key] = entry

        rxnorm_matches = _lookup_combination_rxnorm(ingredients, entry.get("brands"))
        suggestions.append(_build_suggestion(
            ingredients=ingredients,
            separate_medications=_separate_meds_for_ingredients(medications, ingredients),
            rxnorm_matches=rxnorm_matches,
            source="rxclass_seed",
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
        if not _passes_therapeutic_combo_filter(
            ingredients, medications, ingredient_classes,
        ):
            continue

        if not (
            _has_chronic_signal(ing_a, ingredient_classes)
            or _has_chronic_signal(ing_b, ingredient_classes)
        ):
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

        catalog_entry = seed_catalog.get(ingredient_key, {})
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
        ingredient_classes,
    )
    suggestions.extend(graph_suggestions)

    return {
        "combination_suggestion_count": len(suggestions),
        "dynamic_pairs_evaluated": min(len(dynamic_pairs), MAX_DYNAMIC_PAIR_LOOKUPS),
        "graph_suggestions": len(graph_suggestions),
        "suggestions": suggestions,
        "coverage_note": (
            "Suggestions come from RxClass combination seeds (with RxNorm product lookup), "
            f"dynamic RxNorm pair discovery (up to {MAX_DYNAMIC_PAIR_LOOKUPS} pairs), "
            f"and RxNorm graph traversal for multi-ingredient products (3+ ingredients, "
            f"up to {MAX_MULTI_INGREDIENT_SUGGESTIONS}). Dynamic pairs are filtered to avoid "
            "analgesic/OTC mashups."
        ),
    }
