"""Patient-facing cheaper alternatives from Cost Plus + combination helpers.

Surfaces:
• Combination tablets that cover 2+ separate regimen meds (Cost Plus catalog)
• Suggestions from suggest_combination_pills when priced
• Same-drug Cost Plus catalog options with a lower cash estimate

Tone is discussion-only — not instructions to switch alone.
"""

from __future__ import annotations

import re
import sqlite3

from backend.services.optimization.cost import (
    _form_equals,
    _strength_equals,
    lookup_costplus_price,
)
from backend.services.optimization.costplus_loader import DB_PATH, init_costplus_table

# Common label / catalog abbreviations ↔ RxNorm ingredient names.
_INGREDIENT_ALIASES = {
    "hctz": "hydrochlorothiazide",
    "hct": "hydrochlorothiazide",
    "hydrochlorothiazide": "hydrochlorothiazide",
    "smx": "sulfamethoxazole",
    "tmp": "trimethoprim",
}


def _normalize(value: str | None) -> str:
    return (value or "").strip().lower()


def _item_monthly_price(item: dict | None) -> float | None:
    """Cost Plus list price for one monthly fill (prefer without shipping)."""
    match = (item or {}).get("best_match") or {}
    price = match.get("price_without_shipping") or match.get("price_with_shipping")
    if price is None:
        return None
    return float(price)


def _canonical_ingredient(name: str | None) -> str:
    token = _normalize(name)
    token = re.sub(r"\s+", " ", token)
    return _INGREDIENT_ALIASES.get(token, token)


def _split_combo_ingredients(text: str | None) -> list[str]:
    raw = _normalize(text)
    if not raw:
        return []
    parts = re.split(r"\s*(?:/|\+|&| and )\s*", raw)
    ingredients = []
    for part in parts:
        part = part.strip(" -")
        if not part or len(part) < 2:
            continue
        ingredients.append(_canonical_ingredient(part))
    # Dedupe while preserving order
    seen = set()
    unique = []
    for item in ingredients:
        if item in seen:
            continue
        seen.add(item)
        unique.append(item)
    return unique


def _med_label(med: dict) -> str:
    return med.get("generic_name") or med.get("raw_name") or "Medication"


def _med_ingredients(med: dict) -> set[str]:
    ingredients: set[str] = set()
    for item in (med.get("related") or {}).get("IN") or []:
        if item:
            ingredients.add(_canonical_ingredient(item))
    for item in med.get("ingredients") or []:
        if item:
            ingredients.add(_canonical_ingredient(item))
    fallback = _canonical_ingredient(med.get("generic_name") or med.get("raw_name"))
    if fallback:
        ingredients.add(fallback)
    return {item for item in ingredients if item}


def _ingredient_to_separate_meds(medications: list[dict] | None) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for med in medications or []:
        if med.get("status") not in (None, "found"):
            continue
        label = _med_label(med)
        for ingredient in _med_ingredients(med):
            mapping.setdefault(ingredient, [])
            if label not in mapping[ingredient]:
                mapping[ingredient].append(label)
    return mapping


def _price_lookup_from_cost_report(cost_report: dict | None) -> dict[str, float]:
    """Map generic / raw / ingredient keys → monthly Cost Plus estimate."""
    prices: dict[str, float] = {}
    for item in (cost_report or {}).get("cost_items") or []:
        monthly = _item_monthly_price(item)
        if monthly is None:
            continue
        for key in (
            item.get("generic_name"),
            item.get("raw_name"),
            _canonical_ingredient(item.get("generic_name")),
        ):
            if key:
                prices[_normalize(key)] = float(monthly)
                prices[_canonical_ingredient(key)] = float(monthly)
    return prices


def _load_costplus_combination_rows() -> list[dict]:
    init_costplus_table()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute(
        """
        SELECT display_name, active_ingredient, strength, form, brand_generic,
               patient_price_no_shipping, patient_price_with_shipping,
               in_stock, url
        FROM costplus_products
        WHERE (
            active_ingredient LIKE '%/%'
            OR display_name LIKE '%/%'
            OR active_ingredient LIKE '% + %'
        )
        """
    )
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return rows


def _combo_monthly_price(row: dict) -> float | None:
    price = row.get("patient_price_no_shipping")
    if price is None:
        price = row.get("patient_price_with_shipping")
    if price is None:
        return None
    return float(price)


def _matched_separate_meds(
    combo_ingredients: list[str],
    ingredient_meds: dict[str, list[str]],
) -> tuple[list[str], list[str]]:
    """Return (matched_ingredients, distinct medication labels) covered by the combo."""
    matched_ings: list[str] = []
    med_labels: list[str] = []
    used_labels: set[str] = set()

    for ingredient in combo_ingredients:
        candidates = ingredient_meds.get(ingredient) or []
        pick = next((label for label in candidates if label not in used_labels), None)
        if not pick:
            continue
        matched_ings.append(ingredient)
        med_labels.append(pick)
        used_labels.add(pick)

    return matched_ings, med_labels


def _current_cost_for_meds(med_labels: list[str], price_lookup: dict[str, float]) -> float | None:
    total = 0.0
    priced = 0
    for label in med_labels:
        keys = {_normalize(label), _canonical_ingredient(label)}
        monthly = next((price_lookup[k] for k in keys if k in price_lookup), None)
        if monthly is None:
            # Try first token of multi-word labels
            first = _canonical_ingredient(label.split()[0] if label else "")
            monthly = price_lookup.get(first)
        if monthly is not None:
            total += monthly
            priced += 1
    if priced < 2:
        return None
    return round(total, 2)


def discover_costplus_combination_alternatives(
    medications: list[dict] | None,
    cost_report: dict | None,
    *,
    limit: int = 5,
) -> list[dict]:
    """Find Cost Plus combo products that replace 2+ separate regimen medicines."""
    ingredient_meds = _ingredient_to_separate_meds(medications)
    if len(ingredient_meds) < 2:
        return []

    patient_ingredients = set(ingredient_meds.keys())
    price_lookup = _price_lookup_from_cost_report(cost_report)
    best_by_key: dict[frozenset[str], dict] = {}

    for row in _load_costplus_combination_rows():
        combo_ings = _split_combo_ingredients(
            row.get("active_ingredient") or row.get("display_name")
        )
        if len(combo_ings) < 2:
            continue
        if not set(combo_ings).issubset(patient_ingredients) and len(
            set(combo_ings) & patient_ingredients
        ) < 2:
            # Require every combo ingredient to be on the regimen when possible;
            # otherwise require at least two overlapping ingredients from separate meds.
            overlap = [ing for ing in combo_ings if ing in patient_ingredients]
            if len(overlap) < 2:
                continue
            combo_ings = overlap

        if not set(combo_ings).issubset(patient_ingredients):
            continue

        matched_ings, med_labels = _matched_separate_meds(combo_ings, ingredient_meds)
        if len(med_labels) < 2:
            continue

        alt_monthly = _combo_monthly_price(row)
        current_monthly = _current_cost_for_meds(med_labels, price_lookup)
        key = frozenset(matched_ings)
        savings = None
        if alt_monthly is not None and current_monthly is not None:
            savings = round(current_monthly - alt_monthly, 2)

        # Prefer cheaper (or equal) cash estimates; still surface combo when
        # separate prices are missing but the combo itself is priced.
        if savings is not None and savings < -0.5:
            continue

        candidate = {
            "kind": "combination",
            "substitutability_tier": "tier_1_exact",
            "substitutability_label": "Exact equivalent",
            "alternative_name": row.get("display_name") or " / ".join(matched_ings),
            "alternative_strength": row.get("strength"),
            "ingredients": matched_ings,
            "replaces": med_labels,
            "current_monthly_cost": current_monthly,
            "alternative_monthly_cost": round(alt_monthly, 2) if alt_monthly is not None else None,
            "estimated_monthly_savings": savings if savings is not None and savings > 0 else (
                0.0 if savings == 0 else None
            ),
            "pill_burden_reduction": max(0, len(med_labels) - 1),
            "price_source": "Cost Plus Drugs",
            "url": row.get("url"),
            "in_stock": bool(row.get("in_stock")),
            "discovery_source": "costplus_catalog",
        }

        existing = best_by_key.get(key)
        if existing is None:
            best_by_key[key] = candidate
            continue
        # Prefer higher savings, then lower combo price, then in-stock.
        existing_savings = existing.get("estimated_monthly_savings")
        if (savings or -1) > (existing_savings if existing_savings is not None else -1):
            best_by_key[key] = candidate
        elif savings == existing_savings:
            existing_alt = existing.get("alternative_monthly_cost")
            if alt_monthly is not None and (
                existing_alt is None or alt_monthly < existing_alt
            ):
                best_by_key[key] = candidate

    suggestions = list(best_by_key.values())
    suggestions.sort(
        key=lambda item: (
            -(item.get("estimated_monthly_savings") or 0),
            item.get("alternative_monthly_cost") is None,
            item.get("alternative_monthly_cost") or 9999,
        )
    )
    return suggestions[:limit]


def _catalog_entries_equivalent(best: dict, alt: dict) -> bool:
    """Cheaper-equivalent only when strength and form match the current best match."""
    if best.get("strength") or alt.get("strength"):
        if not _strength_equals(alt.get("strength"), best.get("strength")):
            return False
    if best.get("form") or alt.get("form"):
        if not _form_equals(alt.get("form"), best.get("form")):
            return False
    return True


def cheaper_same_drug_alternatives(
    cost_report: dict | None,
    *,
    limit: int = 3,
    min_savings: float = 0.5,
) -> list[dict]:
    """Same medicine, cheaper Cost Plus catalog match at the same strength/form."""
    suggestions: list[dict] = []
    for item in (cost_report or {}).get("cost_items") or []:
        current = _item_monthly_price(item)
        if current is None:
            continue
        med_label = item.get("raw_name") or item.get("generic_name") or "Medication"
        best = item.get("best_match") or {}
        for alt in item.get("alternatives") or []:
            if not _catalog_entries_equivalent(best, alt):
                continue
            alt_price = alt.get("price_without_shipping")
            if alt_price is None:
                alt_price = alt.get("price_with_shipping")
            if alt_price is None:
                continue
            alt_monthly = float(alt_price)
            savings = round(current - alt_monthly, 2)
            if savings < min_savings:
                continue
            suggestions.append({
                "kind": "same_drug",
                "substitutability_tier": alt.get("substitutability_tier") or "tier_2_equivalent_product",
                "substitutability_label": alt.get("substitutability_label") or "Equivalent product",
                "alternative_name": alt.get("display_name") or med_label,
                "alternative_strength": alt.get("strength"),
                "replaces": [med_label],
                "current_monthly_cost": round(current, 2),
                "alternative_monthly_cost": round(alt_monthly, 2),
                "estimated_monthly_savings": savings,
                "pill_burden_reduction": 0,
                "price_source": "Cost Plus Drugs",
                "url": alt.get("url"),
                "in_stock": bool(alt.get("in_stock")),
                "discovery_source": "costplus_alternatives",
            })

    suggestions.sort(key=lambda item: -(item.get("estimated_monthly_savings") or 0))
    # One suggestion per current medicine
    seen = set()
    unique = []
    for item in suggestions:
        key = _normalize((item.get("replaces") or ["?"])[0])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= limit:
            break
    return unique


def _price_combo_query(ingredients: list[str], brands: list[str] | None = None) -> float | None:
    """Look up a combination product cash price via Cost Plus."""
    queries: list[str] = []
    for brand in brands or []:
        if brand:
            queries.append(brand)
    ings = [_canonical_ingredient(i) for i in ingredients]
    # Prefer HCTZ-style catalog names for thiazide combos.
    catalog_ings = []
    for ing in ings:
        if ing == "hydrochlorothiazide":
            catalog_ings.append("hctz")
        else:
            catalog_ings.append(ing)
    if len(catalog_ings) >= 2:
        queries.append(" / ".join(catalog_ings))
        queries.append(" / ".join(reversed(catalog_ings)))
        queries.append(" / ".join(ings))
    for query in queries:
        matches = lookup_costplus_price(query, limit=3)
        for match in matches:
            display = _normalize(match.get("display_name"))
            active = _normalize(match.get("active_ingredient"))
            if "/" not in display and "/" not in active and " hctz" not in active:
                continue
            price = match.get("patient_price_no_shipping")
            if price is None:
                price = match.get("patient_price_with_shipping")
            if price is not None:
                return float(price)
    return None


def suggestions_from_combination_report(
    combination_report: dict | None,
    medications: list[dict] | None,
    cost_report: dict | None,
    *,
    limit: int = 5,
) -> list[dict]:
    """Price RxNorm / seed combination suggestions against Cost Plus when possible."""
    price_lookup = _price_lookup_from_cost_report(cost_report)
    ingredient_meds = _ingredient_to_separate_meds(medications)
    suggestions: list[dict] = []

    for item in (combination_report or {}).get("suggestions") or []:
        ingredients = [
            _canonical_ingredient(ing) for ing in (item.get("ingredients") or []) if ing
        ]
        if len(ingredients) < 2:
            continue
        separate = item.get("separate_medications") or {}
        med_labels: list[str] = []
        for ing in ingredients:
            labels = separate.get(ing) or separate.get(ing.title()) or ingredient_meds.get(ing) or []
            for label in labels:
                if label not in med_labels:
                    med_labels.append(label)
                    break
        if len(med_labels) < 2:
            _, med_labels = _matched_separate_meds(ingredients, ingredient_meds)
        if len(med_labels) < 2:
            continue

        brands = item.get("example_products") or []
        alt_monthly = _price_combo_query(ingredients, brands)
        current_monthly = _current_cost_for_meds(med_labels, price_lookup)
        savings = None
        if alt_monthly is not None and current_monthly is not None:
            savings = round(current_monthly - alt_monthly, 2)
        if savings is not None and savings < -0.5:
            continue

        rxnorm_name = None
        for match in item.get("rxnorm_matches") or []:
            rxnorm_name = match.get("name") or match.get("generic_name")
            if rxnorm_name:
                break
        alt_name = (
            brands[0] if brands else rxnorm_name or " / ".join(ingredients)
        )
        suggestions.append({
            "kind": "combination",
            "substitutability_tier": "tier_1_exact",
            "substitutability_label": "Exact equivalent",
            "alternative_name": alt_name,
            "alternative_strength": None,
            "ingredients": ingredients,
            "replaces": med_labels,
            "current_monthly_cost": current_monthly,
            "alternative_monthly_cost": round(alt_monthly, 2) if alt_monthly is not None else None,
            "estimated_monthly_savings": savings if savings is not None and savings > 0 else (
                0.0 if savings == 0 else None
            ),
            "pill_burden_reduction": item.get("pill_burden_reduction")
            or max(0, len(med_labels) - 1),
            "price_source": "Cost Plus Drugs" if alt_monthly is not None else None,
            "url": None,
            "discovery_source": item.get("discovery_source") or "combination_report",
            "benefit": item.get("benefit"),
        })
        if len(suggestions) >= limit:
            break

    return suggestions


def _alt_title_label(suggestion: dict) -> str:
    alt = suggestion.get("alternative_name") or "another product"
    strength = suggestion.get("alternative_strength")
    return f"{alt} ({strength})" if strength else alt


def _patient_title(suggestion: dict) -> str:
    alt_cost = suggestion.get("alternative_monthly_cost")
    if alt_cost is not None:
        return f"{_alt_title_label(suggestion)} ${alt_cost:g}/month"
    if suggestion.get("kind") == "combination":
        replaces = suggestion.get("replaces") or []
        if len(replaces) >= 2:
            return (
                f"{suggestion.get('alternative_name')} instead of "
                f"{' + '.join(replaces[:3])}"
            )
        return f"Combination option: {suggestion.get('alternative_name')}"
    replaces = (suggestion.get("replaces") or ["this medicine"])[0]
    return f"Lower cash-price option for {replaces}"


def _patient_plain_language(suggestion: dict) -> str:
    alt = suggestion.get("alternative_name") or "another product"
    strength = suggestion.get("alternative_strength")
    alt_label = f"{alt} ({strength})" if strength else alt
    savings = suggestion.get("estimated_monthly_savings")
    alt_cost = suggestion.get("alternative_monthly_cost")
    current = suggestion.get("current_monthly_cost")

    if suggestion.get("kind") == "combination":
        replaces = suggestion.get("replaces") or []
        meds = " and ".join(replaces[:3]) if replaces else "separate medicines"
        parts = [
            f"A single combination tablet ({alt_label}) may replace {meds}, "
            "which can mean fewer pills and possibly a lower cash price."
        ]
    else:
        parts = [
            f"{alt_label} is a lower cash-price Cost Plus listing than your "
            f"current match for {(suggestion.get('replaces') or ['this medicine'])[0]}."
        ]

    if alt_cost is not None and current is not None and savings and savings > 0:
        parts.append(
            f"Estimated cash price: about ${alt_cost:g}/month vs "
            f"${current:g}/month now (about ${savings:g}/month less before shipping)."
        )
    elif alt_cost is not None:
        parts.append(f"Estimated cash price: about ${alt_cost:g}/month before shipping.")
    else:
        parts.append(
            "Ask your pharmacist whether a combination product is available "
            "and how cash or insurance pricing compares."
        )

    parts.append("Discuss with your doctor or pharmacist before changing medicines.")
    return " ".join(parts)


def _finalize_suggestion(suggestion: dict) -> dict:
    entry = dict(suggestion)
    entry["title"] = _patient_title(entry)
    entry["plain_language"] = _patient_plain_language(entry)
    entry["discussion_note"] = (
        "Cheaper alternatives to discuss with your doctor or pharmacist — "
        "not instructions to switch on your own."
    )
    return entry


def build_cheaper_alternatives(
    *,
    medications: list[dict] | None = None,
    cost_report: dict | None = None,
    combination_report: dict | None = None,
    limit: int = 5,
) -> dict:
    """Build patient-facing cheaper-alternative suggestions for the Cost section."""
    combo_from_catalog = discover_costplus_combination_alternatives(
        medications, cost_report, limit=limit
    )
    combo_from_report = suggestions_from_combination_report(
        combination_report, medications, cost_report, limit=limit
    )
    same_drug = cheaper_same_drug_alternatives(cost_report, limit=3)

    merged: list[dict] = []
    seen: set[tuple] = set()

    def _key(item: dict) -> tuple:
        if item.get("kind") == "combination":
            return ("combination", frozenset(item.get("ingredients") or item.get("replaces") or []))
        return (
            "same_drug",
            _normalize((item.get("replaces") or [""])[0]),
            _normalize(item.get("alternative_name")),
        )

    for item in combo_from_catalog + combo_from_report + same_drug:
        key = _key(item)
        if key in seen:
            continue
        # Prefer catalog-priced combination rows over unpriced report rows.
        if item.get("kind") == "combination" and item.get("alternative_monthly_cost") is None:
            # Skip unpriced duplicates if we already have a priced combo for same ings.
            if any(
                existing.get("kind") == "combination"
                and frozenset(existing.get("ingredients") or []) == frozenset(item.get("ingredients") or [])
                and existing.get("alternative_monthly_cost") is not None
                for existing in merged
            ):
                continue
        seen.add(key)
        merged.append(_finalize_suggestion(item))

    merged.sort(
        key=lambda item: (
            0 if item.get("kind") == "combination" else 1,
            -(item.get("estimated_monthly_savings") or 0),
            item.get("alternative_monthly_cost") is None,
        )
    )
    merged = merged[:limit]

    return {
        "suggestion_count": len(merged),
        "suggestions": merged,
        "headline": "Cheaper alternatives to discuss with your doctor or pharmacist",
        "coverage_note": (
            "Cash estimates use Cost Plus Drugs list prices (before shipping), "
            "not insurance copays. Combination ideas come from the Cost Plus catalog "
            "and regimen combination checks when available."
        ),
    }
