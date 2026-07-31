"""
Neutral reproductive safety context utilities for Clinical Intelligence.

Pregnancy status gating and missing-context detection. No finding emission.
"""

from __future__ import annotations

from backend.services.clinical.contraindication_detection import _pregnancy_applicable
from backend.services.knowledge.reproductive_safety_catalog import missing_pregnancy_safety_note

__all__ = [
    "is_reproductive_safety_applicable",
    "missing_reproductive_safety_context_note",
    "reproductive_safety_context_snapshot",
]


def is_reproductive_safety_applicable(patient: dict | None) -> bool:
    return _pregnancy_applicable(patient)


def reproductive_safety_context_snapshot(patient: dict | None) -> dict:
    patient = patient or {}
    return {
        "pregnant": patient.get("pregnant"),
        "pregnancy_trimester": patient.get("pregnancy_trimester"),
    }


def missing_reproductive_safety_context_note(patient: dict | None) -> str | None:
    if is_reproductive_safety_applicable(patient):
        return None
    return missing_pregnancy_safety_note()
