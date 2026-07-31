"""Governed medication-pair matching for source-derived guideline criteria."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.medication_concept_matcher import (
    regimen_has_qualifying_medication_concepts,
)


def matched_medications_for_concepts(
    medications: list[dict[str, Any]],
    concepts: list[dict[str, Any]],
) -> list[str]:
    names: list[str] = []
    for med in medications or []:
        if not isinstance(med, dict):
            continue
        if med.get("status") not in {None, "found"}:
            continue
        from backend.services.knowledge.medication_concept_matcher import _med_matches_concept

        if any(_med_matches_concept(med, concept) for concept in concepts):
            label = med.get("generic_name") or med.get("raw_name")
            if label:
                names.append(str(label))
    return names


def pair_concurrent_exposure_match(
    *,
    medications: list[dict[str, Any]],
    subject_concepts: list[dict[str, Any]],
    object_concepts: list[dict[str, Any]],
) -> tuple[bool, list[str], list[str]]:
    """Return whether both medication concept groups are concurrently present."""
    subject_matches = matched_medications_for_concepts(medications, subject_concepts)
    object_matches = matched_medications_for_concepts(medications, object_concepts)
    if not subject_concepts or not object_concepts:
        return False, subject_matches, object_matches
    has_subject = regimen_has_qualifying_medication_concepts(medications, subject_concepts)
    has_object = regimen_has_qualifying_medication_concepts(medications, object_concepts)
    return bool(has_subject and has_object), subject_matches, object_matches
