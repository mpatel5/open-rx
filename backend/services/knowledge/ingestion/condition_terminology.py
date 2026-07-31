"""Versioned governed clinical-condition terminology — normalization only."""

from __future__ import annotations

from typing import Any

CLINICAL_CONDITION_TERMINOLOGY_VERSION = "clinical_condition_terminology_v2"

# Canonical concept aliases derived from source language only.
# This module does not encode severities, actions, thresholds, or patient-selection rules.
_CONCEPT_ALIASES: dict[str, dict[str, Any]] = {
    "pregnancy": {
        "concept_id": "pregnancy",
        "terminology_system": "openrx_clinical_condition_v1",
        "source_token_aliases": ("pregnancy", "pregnant"),
    },
    "anuria": {
        "concept_id": "anuria",
        "terminology_system": "openrx_clinical_condition_v1",
        "source_token_aliases": ("anuria",),
    },
    "renal_impairment": {
        "concept_id": "renal_impairment",
        "terminology_system": "openrx_clinical_condition_v1",
        "source_token_aliases": ("renal impairment", "renal", "renally", "kidney"),
    },
    "atrial_fibrillation": {
        "concept_id": "atrial_fibrillation",
        "terminology_system": "openrx_clinical_condition_v1",
        "source_token_aliases": ("atrial fibrillation", "atrial", "afib", "fibrillation"),
    },
}


def terminology_version() -> str:
    return CLINICAL_CONDITION_TERMINOLOGY_VERSION


def normalize_source_token(source_token: str) -> dict[str, Any] | None:
    """Normalize a source-derived token to a canonical concept id."""
    normalized = str(source_token or "").strip().lower()
    if not normalized:
        return None
    for concept in _CONCEPT_ALIASES.values():
        aliases = {alias.lower() for alias in concept.get("source_token_aliases") or ()}
        if normalized in aliases:
            return {
                "concept_id": concept["concept_id"],
                "terminology_system": concept["terminology_system"],
                "terminology_version": CLINICAL_CONDITION_TERMINOLOGY_VERSION,
                "source_token": normalized,
            }
    return None


def list_terminology_concept_ids() -> tuple[str, ...]:
    return tuple(sorted(_CONCEPT_ALIASES))
