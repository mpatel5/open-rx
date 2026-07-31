"""Normalize patient and regimen inputs for Clinical Intelligence."""

from __future__ import annotations

from typing import Any


def normalize_patient_facts(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a normalized patient-facts envelope without clinical decisions."""
    return {
        "demographics": {
            "age": patient.get("age"),
            "sex": patient.get("sex"),
            "weight_kg": patient.get("weight_kg"),
            "height_cm": patient.get("height_cm"),
        },
        "conditions": list(patient.get("conditions") or []),
        "allergies": list(patient.get("allergies") or []),
        "labs": dict(patient.get("labs") or {}),
        "flags": dict(patient.get("flags") or {}),
        "pregnancy": patient.get("pregnancy"),
        "lactation": patient.get("lactation"),
        "regimen_size": len(medications),
        "medications": medications,
    }
