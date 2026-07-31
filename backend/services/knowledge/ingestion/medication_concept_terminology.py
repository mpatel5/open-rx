"""Versioned medication-concept terminology for source-derived regimen gaps."""

from __future__ import annotations

import re
from typing import Any

CLINICAL_MEDICATION_CONCEPT_TERMINOLOGY_VERSION = "clinical_medication_concept_terminology_v2"

# Governed medication concepts keyed by normalized source phrase.
_SOURCE_PHRASE_TO_CONCEPT: dict[str, dict[str, Any]] = {
    "vitamin k antagonist": {
        "concept_id": "vitamin_k_antagonist",
        "rxclass_names": ["Vitamin K Antagonist"],
        "rxnorm_ingredients": ["warfarin"],
        "rxnorm_codes": [{"system": "rxnorm", "code": "11289", "display": "warfarin"}],
    },
    "direct factor xa inhibitor": {
        "concept_id": "direct_factor_xa_inhibitor",
        "rxclass_names": ["Direct Factor Xa Inhibitor"],
        "rxnorm_ingredients": ["apixaban", "rivaroxaban", "edoxaban"],
        "rxnorm_codes": [
            {"system": "rxnorm", "code": "1364430", "display": "apixaban"},
            {"system": "rxnorm", "code": "1114195", "display": "rivaroxaban"},
            {"system": "rxnorm", "code": "1599538", "display": "edoxaban"},
        ],
    },
    "direct thrombin inhibitor": {
        "concept_id": "direct_thrombin_inhibitor",
        "rxclass_names": ["Direct Thrombin Inhibitor"],
        "rxnorm_ingredients": ["dabigatran"],
        "rxnorm_codes": [{"system": "rxnorm", "code": "1037042", "display": "dabigatran"}],
    },
    "nonsteroidal anti-inflammatory": {
        "concept_id": "nonsteroidal_anti_inflammatory_drug",
        "rxclass_names": ["Nonsteroidal Anti-inflammatory Drug"],
        "rxnorm_ingredients": [
            "ibuprofen",
            "naproxen",
            "ketorolac",
            "indomethacin",
            "diclofenac",
            "meloxicam",
            "celecoxib",
        ],
        "rxnorm_codes": [
            {"system": "rxnorm", "code": "5640", "display": "ibuprofen"},
            {"system": "rxnorm", "code": "7258", "display": "naproxen"},
            {"system": "rxnorm", "code": "35827", "display": "ketorolac"},
            {"system": "rxnorm", "code": "5781", "display": "indomethacin"},
            {"system": "rxnorm", "code": "3355", "display": "diclofenac"},
            {"system": "rxnorm", "code": "41493", "display": "meloxicam"},
            {"system": "rxnorm", "code": "140587", "display": "celecoxib"},
        ],
    },
    "oral anticoagulation": {
        "concept_id": "oral_anticoagulant",
        "rxclass_names": [
            "Vitamin K Antagonist",
            "Direct Factor Xa Inhibitor",
            "Direct Thrombin Inhibitor",
        ],
        "rxnorm_ingredients": ["warfarin", "apixaban", "rivaroxaban", "edoxaban", "dabigatran"],
        "rxnorm_codes": [
            {"system": "rxnorm", "code": "11289", "display": "warfarin"},
            {"system": "rxnorm", "code": "1364430", "display": "apixaban"},
            {"system": "rxnorm", "code": "1114195", "display": "rivaroxaban"},
            {"system": "rxnorm", "code": "1599538", "display": "edoxaban"},
            {"system": "rxnorm", "code": "1037042", "display": "dabigatran"},
        ],
    },
    "anticoagulation": {
        "concept_id": "oral_anticoagulant",
        "rxclass_names": [
            "Vitamin K Antagonist",
            "Direct Factor Xa Inhibitor",
            "Direct Thrombin Inhibitor",
        ],
        "rxnorm_ingredients": ["warfarin", "apixaban", "rivaroxaban", "edoxaban", "dabigatran"],
        "rxnorm_codes": [
            {"system": "rxnorm", "code": "11289", "display": "warfarin"},
            {"system": "rxnorm", "code": "1364430", "display": "apixaban"},
            {"system": "rxnorm", "code": "1114195", "display": "rivaroxaban"},
            {"system": "rxnorm", "code": "1599538", "display": "edoxaban"},
            {"system": "rxnorm", "code": "1037042", "display": "dabigatran"},
        ],
    },
}


def medication_terminology_version() -> str:
    return CLINICAL_MEDICATION_CONCEPT_TERMINOLOGY_VERSION


def _normalize_source_phrase(phrase: str) -> str:
    return re.sub(r"\s+", " ", str(phrase or "").strip().lower())


def extract_qualifying_medication_concepts_from_source(
    source_text: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
  Extract governed qualifying medication concepts referenced in source language.

  Returns concept records for evaluator derivation and provenance mappings.
  """
    lower = _normalize_source_phrase(source_text)
    concepts: list[dict[str, Any]] = []
    mappings: list[dict[str, Any]] = []
    seen: set[str] = set()
    for phrase, concept in _SOURCE_PHRASE_TO_CONCEPT.items():
        if phrase not in lower:
            continue
        concept_id = concept["concept_id"]
        if concept_id in seen:
            continue
        seen.add(concept_id)
        record = {
            "conceptId": concept_id,
            "sourcePhrase": phrase,
            "terminologySystem": "openrx_medication_concept_v1",
            "terminologyVersion": CLINICAL_MEDICATION_CONCEPT_TERMINOLOGY_VERSION,
            "rxclassNames": list(concept["rxclass_names"]),
            "rxnormIngredients": list(concept["rxnorm_ingredients"]),
            "rxnormCodes": list(concept["rxnorm_codes"]),
        }
        concepts.append(record)
        mappings.append(
            {
                "sourcePhrase": phrase,
                "conceptId": concept_id,
                "terminologySystem": "openrx_medication_concept_v1",
                "terminologyVersion": CLINICAL_MEDICATION_CONCEPT_TERMINOLOGY_VERSION,
                "rxclassNames": list(concept["rxclass_names"]),
                "rxnormIngredients": list(concept["rxnorm_ingredients"]),
            }
        )
    specific_anticoagulant_ids = {
        "vitamin_k_antagonist",
        "direct_factor_xa_inhibitor",
        "direct_thrombin_inhibitor",
    }
    concept_ids = {record["conceptId"] for record in concepts}
    if concept_ids & specific_anticoagulant_ids and "oral_anticoagulant" in concept_ids:
        concepts = [record for record in concepts if record["conceptId"] != "oral_anticoagulant"]
        mappings = [record for record in mappings if record["conceptId"] != "oral_anticoagulant"]
    return concepts, mappings
