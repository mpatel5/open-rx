"""Governed medication concept matching tests."""

from __future__ import annotations

from backend.services.knowledge.medication_concept_matcher import (
    regimen_has_qualifying_medication_concepts,
)
from backend.services.knowledge.ingestion.medication_concept_terminology import (
    extract_qualifying_medication_concepts_from_source,
)


def _concepts():
    concepts, _mappings = extract_qualifying_medication_concepts_from_source(
        "oral anticoagulation with a vitamin K antagonist or a direct factor Xa inhibitor "
        "or direct thrombin inhibitor"
    )
    return concepts


def test_ingredient_level_warfarin_matches_vitamin_k_antagonist_concept():
    concepts = _concepts()
    assert regimen_has_qualifying_medication_concepts(
        [{"status": "found", "generic_name": "warfarin", "rxcui": "11289"}],
        concepts,
    )


def test_brand_apixaban_matches_direct_factor_xa_inhibitor_concept():
    concepts = _concepts()
    assert regimen_has_qualifying_medication_concepts(
        [
            {
                "status": "found",
                "generic_name": "apixaban",
                "raw_name": "Eliquis 5 mg",
                "rxcui": "1364430",
                "related_concepts": ["Direct Factor Xa Inhibitor"],
            }
        ],
        concepts,
    )


def test_dabigatran_matches_direct_thrombin_inhibitor_concept():
    concepts = _concepts()
    assert regimen_has_qualifying_medication_concepts(
        [{"status": "found", "generic_name": "dabigatran", "rxcui": "1037042"}],
        concepts,
    )
