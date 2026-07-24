"""Versioned governed clinical-condition terminology for CI extraction binding."""

from __future__ import annotations

from typing import Any

CLINICAL_CONDITION_TERMINOLOGY_VERSION = "clinical_condition_terminology_v1"

# Nonclinical terminology concepts. Aliases support source-token lookup only;
# concepts are not drug-specific and do not encode expected clinical actions.
_TERMINOLOGY_CONCEPTS: dict[str, dict[str, Any]] = {
    "pregnancy": {
        "concept_id": "pregnancy",
        "terminology_system": "openrx_clinical_condition_v1",
        "source_token_aliases": ("pregnancy", "pregnant"),
        "trigger_id": "pregnancy",
        "applicability": {
            "kind": "all",
            "expressions": [
                {
                    "kind": "presence",
                    "factType": "demographic",
                    "code": "pregnant",
                    "expected": True,
                },
                {
                    "kind": "not",
                    "expression": {
                        "kind": "comparison",
                        "factType": "demographic",
                        "code": "age",
                        "operator": ">=",
                        "value": 55,
                    },
                },
            ],
        },
    },
    "anuria": {
        "concept_id": "anuria",
        "terminology_system": "openrx_clinical_condition_v1",
        "source_token_aliases": ("anuria",),
        "trigger_id": "anuria",
        "applicability": {
            "kind": "presence",
            "factType": "diagnosis",
            "code": "anuria",
            "expected": True,
        },
    },
    "renal_impairment": {
        "concept_id": "renal_impairment",
        "terminology_system": "openrx_clinical_condition_v1",
        "source_token_aliases": ("renal", "renally", "kidney"),
        "trigger_id": "renal_impairment",
        "applicability": {
            "kind": "presence",
            "factType": "diagnosis",
            "code": "renal_impairment",
            "expected": True,
        },
    },
}


def terminology_version() -> str:
    return CLINICAL_CONDITION_TERMINOLOGY_VERSION


def resolve_condition_binding(source_token: str) -> dict[str, Any] | None:
    """Map a source-extracted condition token to governed patient-fact applicability."""
    normalized = str(source_token or "").strip().lower()
    if not normalized:
        return None
    for concept in _TERMINOLOGY_CONCEPTS.values():
        aliases = {alias.lower() for alias in concept.get("source_token_aliases") or ()}
        if normalized in aliases:
            return {
                "concept_id": concept["concept_id"],
                "terminology_system": concept["terminology_system"],
                "terminology_version": CLINICAL_CONDITION_TERMINOLOGY_VERSION,
                "trigger_id": concept.get("trigger_id"),
                "applicability": concept["applicability"],
            }
    return None


def list_terminology_concept_ids() -> tuple[str, ...]:
    return tuple(sorted(_TERMINOLOGY_CONCEPTS))
