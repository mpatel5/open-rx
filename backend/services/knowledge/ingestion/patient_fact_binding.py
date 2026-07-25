"""Versioned patient-fact bindings for normalized clinical concepts."""

from __future__ import annotations

from typing import Any

CLINICAL_PATIENT_FACT_BINDING_VERSION = "clinical_patient_fact_binding_v1"


def binding_version() -> str:
    return CLINICAL_PATIENT_FACT_BINDING_VERSION


def bind_concept_to_patient_facts(concept_id: str) -> dict[str, Any] | None:
    """
    Map a canonical concept to evaluator applicability expressions.

    Kept separate from terminology normalization so terminology alone cannot
    create a clinical finding.
    """
    bindings: dict[str, dict[str, Any]] = {
        "pregnancy": {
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
            "trigger_id": "anuria",
            "applicability": {
                "kind": "presence",
                "factType": "diagnosis",
                "code": "anuria",
                "expected": True,
            },
        },
        "renal_impairment": {
            "trigger_id": "renal_impairment",
            "applicability": {
                "kind": "presence",
                "factType": "diagnosis",
                "code": "renal_impairment",
                "expected": True,
            },
        },
        "atrial_fibrillation": {
            "trigger_id": "atrial_fibrillation",
            "applicability": {
                "kind": "presence",
                "factType": "diagnosis",
                "code": "atrial_fibrillation",
                "expected": True,
            },
        },
    }
    binding = bindings.get(concept_id)
    if binding is None:
        return None
    return {
        **binding,
        "binding_version": CLINICAL_PATIENT_FACT_BINDING_VERSION,
    }
