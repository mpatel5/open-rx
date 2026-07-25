"""Governed medication-concept matching for evaluator derivation gates."""

from __future__ import annotations

from typing import Any

from backend.services.normalization.matcher import find_meds_by_rxclass
from backend.services.clinical.allergy_detection import _get_ingredients, _normalize


def _fold(value: str | None) -> str:
    return _normalize(value).replace("-", " ")


def _med_matches_concept(med: dict[str, Any], concept: dict[str, Any]) -> bool:
    if med.get("status") not in {None, "found"}:
        return False

    rxnorm_codes = {
        str(item.get("code"))
        for item in concept.get("rxnormCodes") or []
        if item.get("code")
    }
    med_rxcui = str(med.get("rxcui") or "")
    if med_rxcui and med_rxcui in rxnorm_codes:
        return True

    ingredient_names = {_fold(item) for item in concept.get("rxnormIngredients") or [] if item}
    med_ingredients = {_fold(item) for item in _get_ingredients(med)}
    generic = _fold(med.get("generic_name") or med.get("raw_name"))
    if ingredient_names and (
        ingredient_names.intersection(med_ingredients)
        or any(name in generic for name in ingredient_names if name)
    ):
        return True

    rxclass_names = [str(item) for item in concept.get("rxclassNames") or [] if item]
    if rxclass_names and find_meds_by_rxclass([med], rxclass_names):
        return True

    return False


def regimen_has_qualifying_medication_concepts(
    medications: list[dict[str, Any]],
    concepts: list[dict[str, Any]],
) -> bool:
    """Return True when any medication matches a governed qualifying concept."""
    if not concepts:
        return False
    for med in medications or []:
        if not isinstance(med, dict):
            continue
        if any(_med_matches_concept(med, concept) for concept in concepts):
            return True
    return False
