"""
RxClass-first medication matching — no hardcoded drug ingredient lists.

Rules reference RxNorm drug classes resolved at normalization time. Patient
medication rows supply ingredients and related_concepts from RxNorm.
"""

from __future__ import annotations

from backend.services.safety.allergies import _get_ingredients, _normalize

# RxNorm class names that satisfy rule keywords (e.g. warfarin → VKORC1 inhibitors, not "VK antagonist").
_RXCLASS_KEYWORD_SYNONYMS: dict[str, list[str]] = {
    "vitamin k antagonist": [
        "vitamin k antagonist",
        "vitamin k epoxide reductase",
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


def _expand_rxclass_needles(keyword: str) -> list[str]:
    normalized = _normalize(keyword)
    if not normalized:
        return []
    synonyms = _RXCLASS_KEYWORD_SYNONYMS.get(normalized)
    if synonyms:
        return [_normalize(item) for item in synonyms if item]
    return [normalized]


def _keywords_imply_oral_anticoagulant(keywords: list[str]) -> bool:
    return any(_normalize(keyword) in _ORAL_ANTICOAGULANT_CLASS_KEYWORDS for keyword in keywords)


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
    for keyword in keywords:
        for needle in _expand_rxclass_needles(keyword):
            for med_class in classes:
                if needle in med_class or med_class in needle:
                    return med_class
    return None


def regimen_has_rxclass(medications: list[dict], keywords: list[str]) -> bool:
    if class_keyword_match(regimen_classes(medications), keywords) is not None:
        return True
    if _keywords_imply_oral_anticoagulant(keywords):
        return any(_med_is_oral_anticoagulant(med) for med in medications)
    return False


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
        if not matched:
            continue
        hits.append({
            "medication": med.get("generic_name") or med.get("raw_name"),
            "raw_name": med.get("raw_name"),
            "rxcui": med.get("rxcui"),
            "matched_trigger": matched,
        })
    return hits


def meds_matching_classes(medications: list[dict], class_keywords: list[str]) -> list[str]:
    names = set()
    for med in find_meds_by_rxclass(medications, class_keywords):
        names.add(med.get("generic_name") or med.get("raw_name"))
    return sorted(names)
