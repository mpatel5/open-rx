"""
RxClass-first medication matching — no hardcoded drug ingredient lists.

Rules reference RxNorm drug classes resolved at normalization time. Patient
medication rows supply ingredients and related_concepts from RxNorm.
"""

from __future__ import annotations

from backend.services.clinical.allergy_detection import _get_ingredients, _normalize

# RxNorm class names that satisfy rule keywords (e.g. warfarin → VKORC1 inhibitors, not "VK antagonist").
_RXCLASS_KEYWORD_SYNONYMS: dict[str, list[str]] = {
    "vitamin k antagonist": [
        "vitamin k antagonist",
        "vitamin k epoxide reductase",
    ],
    "ace inhibitor": [
        "ace inhibitor",
        "angiotensin converting enzyme",
        "angiotensin-converting enzyme",
    ],
    "angiotensin converting enzyme": [
        "angiotensin converting enzyme",
        "angiotensin-converting enzyme",
        "ace inhibitor",
    ],
    "angiotensin converting enzyme inhibitor": [
        "angiotensin converting enzyme",
        "angiotensin-converting enzyme",
        "ace inhibitor",
    ],
    "angiotensin receptor antagonist": [
        "angiotensin receptor",
        "angiotensin ii receptor",
        "arb",
    ],
    "angiotensin ii receptor": [
        "angiotensin ii receptor",
        "angiotensin receptor",
    ],
    "aldosterone antagonist": [
        "aldosterone antagonist",
        "mineralocorticoid receptor",
    ],
    "mineralocorticoid": [
        "mineralocorticoid",
        "aldosterone antagonist",
    ],
    "long-acting muscarinic": [
        "long-acting muscarinic",
        "long acting muscarinic",
        "antimuscarinic",
    ],
    "long acting muscarinic": [
        "long-acting muscarinic",
        "long acting muscarinic",
        "antimuscarinic",
    ],
    "long-acting beta adrenergic": [
        "long-acting beta",
        "long acting beta",
        "beta 2 agonist",
        "beta2 agonist",
    ],
    "long acting beta": [
        "long-acting beta",
        "long acting beta",
        "beta 2 agonist",
        "beta2 agonist",
    ],
}

_ORAL_ANTICOAGULANT_INGREDIENTS = frozenset({
    "warfarin",
    "apixaban",
    "rivaroxaban",
    "dabigatran",
    "edoxaban",
})

_ORAL_ANTICOAGULANT_CLASS_KEYWORDS = frozenset({
    "vitamin k antagonist",
    "direct factor xa inhibitor",
    "direct thrombin inhibitor",
    "anticoagulant",
})

# Ingredient fallbacks when RxClass labels are missing or hyphenated differently.
_CLASS_KEYWORD_INGREDIENTS: dict[str, frozenset[str]] = {
    "ace inhibitor": frozenset({
        "lisinopril", "enalapril", "ramipril", "benazepril", "captopril",
        "fosinopril", "quinapril", "trandolapril", "perindopril", "moexipril",
    }),
    "angiotensin converting enzyme": frozenset({
        "lisinopril", "enalapril", "ramipril", "benazepril", "captopril",
        "fosinopril", "quinapril", "trandolapril", "perindopril", "moexipril",
    }),
    "angiotensin receptor antagonist": frozenset({
        "losartan", "valsartan", "olmesartan", "irbesartan", "candesartan",
        "telmisartan", "azilsartan",
    }),
    "angiotensin ii receptor": frozenset({
        "losartan", "valsartan", "olmesartan", "irbesartan", "candesartan",
        "telmisartan", "azilsartan",
    }),
    "aldosterone antagonist": frozenset({
        "spironolactone", "eplerenone", "finerenone",
    }),
    "potassium-sparing diuretic": frozenset({
        "spironolactone", "eplerenone", "amiloride", "triamterene", "finerenone",
    }),
    "mineralocorticoid": frozenset({
        "spironolactone", "eplerenone", "finerenone",
    }),
    "long-acting muscarinic": frozenset({
        "tiotropium", "umeclidinium", "glycopyrrolate", "aclidinium", "revefenacin",
    }),
    "long acting muscarinic": frozenset({
        "tiotropium", "umeclidinium", "glycopyrrolate", "aclidinium", "revefenacin",
    }),
    "antimuscarinic": frozenset({
        "tiotropium", "umeclidinium", "glycopyrrolate", "aclidinium", "revefenacin",
    }),
    "long-acting beta adrenergic": frozenset({
        "salmeterol", "formoterol", "vilanterol", "indacaterol", "olodaterol",
    }),
    "long acting beta": frozenset({
        "salmeterol", "formoterol", "vilanterol", "indacaterol", "olodaterol",
    }),
    "antiplatelet": frozenset({
        "aspirin", "clopidogrel", "prasugrel", "ticagrelor", "dipyridamole",
    }),
    "platelet aggregation inhibitor": frozenset({
        "aspirin", "clopidogrel", "prasugrel", "ticagrelor", "dipyridamole",
    }),
    "nonsteroidal anti-inflammatory": frozenset({
        "ibuprofen", "naproxen", "diclofenac", "meloxicam", "celecoxib",
        "indomethacin", "ketorolac",
    }),
}


def _fold_match_text(value: str | None) -> str:
    """Lowercase and collapse hyphens so ACE RxNorm labels match rule keywords."""
    return _normalize(value).replace("-", " ")


def _expand_rxclass_needles(keyword: str) -> list[str]:
    normalized = _normalize(keyword)
    if not normalized:
        return []
    synonyms = _RXCLASS_KEYWORD_SYNONYMS.get(normalized) or _RXCLASS_KEYWORD_SYNONYMS.get(
        _fold_match_text(normalized)
    )
    if synonyms:
        return [_fold_match_text(item) for item in synonyms if item]
    return [_fold_match_text(normalized)]


def _keywords_imply_oral_anticoagulant(keywords: list[str]) -> bool:
    folded_keywords = {_fold_match_text(item) for item in _ORAL_ANTICOAGULANT_CLASS_KEYWORDS}
    return any(_fold_match_text(keyword) in folded_keywords for keyword in keywords)


def _ingredient_fallback_hits(keywords: list[str]) -> set[str]:
    hits: set[str] = set()
    for keyword in keywords:
        folded = _fold_match_text(keyword)
        for key, ingredients in _CLASS_KEYWORD_INGREDIENTS.items():
            key_folded = _fold_match_text(key)
            if folded == key_folded or folded in key_folded or key_folded in folded:
                hits.update(ingredients)
    return hits


def _med_matches_class_ingredient_fallback(med: dict, keywords: list[str]) -> bool:
    fallback = _ingredient_fallback_hits(keywords)
    if not fallback:
        return False
    ingredients = {_fold_match_text(item) for item in _get_ingredients(med)}
    generic = _fold_match_text(med.get("generic_name") or med.get("raw_name") or "")
    for ingredient in fallback:
        needle = _fold_match_text(ingredient)
        if any(needle in item or item in needle for item in ingredients):
            return True
        if needle and needle in generic:
            return True
    return False


def _med_is_oral_anticoagulant(med: dict) -> bool:
    if med.get("status") != "found":
        return False
    ingredients = {_normalize(item) for item in _get_ingredients(med)}
    generic = _normalize(med.get("generic_name") or med.get("raw_name") or "")
    for ingredient in _ORAL_ANTICOAGULANT_INGREDIENTS:
        if any(ingredient in item or item in ingredient for item in ingredients):
            return True
        if ingredient in generic:
            return True
    return False


def med_classes(med: dict) -> set[str]:
    classes = med.get("related_concepts") or med.get("drug_classes") or []
    return {_normalize(item) for item in classes if item}


def regimen_ingredients(medications: list[dict]) -> set[str]:
    ingredients: set[str] = set()
    for med in medications:
        if med.get("status") != "found":
            continue
        ingredients.update(_get_ingredients(med))
    return ingredients


def regimen_classes(medications: list[dict]) -> set[str]:
    classes: set[str] = set()
    for med in medications:
        if med.get("status") != "found":
            continue
        classes.update(med_classes(med))
    return classes


def class_keyword_match(classes: set[str], keywords: list[str]) -> str | None:
    folded_classes = {cls: _fold_match_text(cls) for cls in classes}
    for keyword in keywords:
        for needle in _expand_rxclass_needles(keyword):
            for original, folded in folded_classes.items():
                if needle in folded or folded in needle:
                    return original
    return None


def regimen_has_rxclass(medications: list[dict], keywords: list[str]) -> bool:
    if class_keyword_match(regimen_classes(medications), keywords) is not None:
        return True
    if _keywords_imply_oral_anticoagulant(keywords):
        return any(_med_is_oral_anticoagulant(med) for med in medications)
    return any(
        med.get("status") == "found" and _med_matches_class_ingredient_fallback(med, keywords)
        for med in medications
    )


def regimen_has_all_rxclass_groups(medications: list[dict], groups: list[list[str]]) -> bool:
    """Each inner group must match at least one med class keyword."""
    classes = regimen_classes(medications)
    for group in groups:
        if class_keyword_match(classes, group) is not None:
            continue
        if _keywords_imply_oral_anticoagulant(group) and any(
            _med_is_oral_anticoagulant(med) for med in medications
        ):
            continue
        if any(
            med.get("status") == "found" and _med_matches_class_ingredient_fallback(med, group)
            for med in medications
        ):
            continue
        return False
    return True


def find_meds_by_rxclass(medications: list[dict], keywords: list[str]) -> list[dict]:
    hits: list[dict] = []
    check_ingredients = _keywords_imply_oral_anticoagulant(keywords)
    for med in medications:
        if med.get("status") != "found":
            continue
        matched = class_keyword_match(med_classes(med), keywords)
        if matched:
            hits.append({**med, "matched_rxclass": matched})
        elif check_ingredients and _med_is_oral_anticoagulant(med):
            hits.append({**med, "matched_rxclass": "oral anticoagulant (ingredient)"})
        elif _med_matches_class_ingredient_fallback(med, keywords):
            hits.append({**med, "matched_rxclass": "ingredient fallback"})
    return hits


def _med_matches_ingredient_keywords(med: dict, keywords: list[str]) -> bool:
    if not keywords:
        return False
    ingredients = {_normalize(i) for i in _get_ingredients(med)}
    generic = _normalize(med.get("generic_name") or med.get("raw_name") or "")
    for keyword in keywords:
        needle = _normalize(keyword)
        if any(needle in ing or ing in needle for ing in ingredients):
            return True
        if needle and needle in generic:
            return True
    return False


def find_meds_for_rule(medications: list[dict], rule: dict) -> list[dict]:
    """Resolve meds for a JSON rule via RxNorm drug classes and/or ingredient keywords.

    RxCUI-first: enriched rules carry ingredient_rxcuis (TTY=IN), matched by
    intersection with the med's ingredient_rxcuis before any name matching.
    """
    from backend.services.normalization.rxcui_match import rxcui_intersects

    rxclass_keywords = rule.get("rxclass_keywords") or []
    ingredient_keywords = rule.get("ingredient_keywords") or []
    hits: list[dict] = []
    seen: set[str] = set()

    for med in medications:
        if med.get("status") != "found":
            continue
        key = (med.get("rxcui") or med.get("generic_name") or med.get("raw_name") or "").lower()
        if key in seen:
            continue

        matched_rxclass = class_keyword_match(med_classes(med), rxclass_keywords) if rxclass_keywords else None
        matched_ingredient = (
            rxcui_intersects(rule.get("ingredient_rxcuis"), med)
            or _med_matches_ingredient_keywords(med, ingredient_keywords)
        )
        if not matched_rxclass and rxclass_keywords and _keywords_imply_oral_anticoagulant(rxclass_keywords):
            if _med_is_oral_anticoagulant(med):
                matched_rxclass = "oral anticoagulant (ingredient)"
        if not matched_rxclass and rxclass_keywords and _med_matches_class_ingredient_fallback(med, rxclass_keywords):
            matched_rxclass = "ingredient fallback"

        if rxclass_keywords and ingredient_keywords:
            if not matched_rxclass and not matched_ingredient:
                continue
        elif rxclass_keywords:
            if not matched_rxclass:
                continue
        elif ingredient_keywords:
            if not matched_ingredient:
                continue
        else:
            continue

        seen.add(key)
        payload = dict(med)
        if matched_rxclass:
            payload["matched_rxclass"] = matched_rxclass
        if matched_ingredient:
            payload["matched_ingredient_keywords"] = ingredient_keywords
        hits.append(payload)
    return hits


def matches_rule_classes(
    medications: list[dict],
    required_class_keywords: list[str],
) -> bool:
    if not required_class_keywords:
        return False
    return regimen_has_rxclass(medications, required_class_keywords)


def discouraged_meds(medications: list[dict], class_keywords: list[str]) -> list[dict]:
    hits: list[dict] = []
    for med in medications:
        if med.get("status") != "found":
            continue
        matched = class_keyword_match(med_classes(med), class_keywords)
        if not matched and not _med_matches_class_ingredient_fallback(med, class_keywords):
            continue
        hits.append({
            "medication": med.get("generic_name") or med.get("raw_name"),
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "matched_trigger": matched or "ingredient fallback",
        })
    return hits


def meds_matching_classes(medications: list[dict], class_keywords: list[str]) -> list[str]:
    names = set()
    for med in find_meds_by_rxclass(medications, class_keywords):
        names.add(med.get("generic_name") or med.get("raw_name"))
    return sorted(names)
