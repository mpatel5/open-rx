"""
Neutral pregnancy context utilities for Clinical Intelligence.

Normalize pregnancy status, trimester, and missing-context detection.
Does not evaluate rules or emit findings.
"""

from __future__ import annotations

from backend.services.knowledge.pregnancy_dosing_rules import (
    MISSING_PREGNANCY_NOTE,
    TRIMESTER_KEYS,
)

__all__ = [
    "MISSING_PREGNANCY_NOTE",
    "is_pregnant",
    "missing_pregnancy_context_note",
    "pregnancy_context_snapshot",
]


def is_pregnant(patient: dict | None) -> bool:
    return bool((patient or {}).get("pregnant"))


def pregnancy_context_snapshot(patient: dict | None) -> dict:
    """Return normalized pregnancy context fields already supported by the patient model."""
    patient = patient or {}
    labs = patient.get("labs") or {}
    snapshot = {
        "pregnant": patient.get("pregnant"),
        "pregnancy_trimester": patient.get("pregnancy_trimester"),
    }
    for key in TRIMESTER_KEYS:
        if key in patient and patient.get(key) is not None:
            snapshot[key] = patient.get(key)
    for key in ("tsh", "free_t4", "glucose", "a1c"):
        if labs.get(key) is not None:
            snapshot.setdefault("pregnancy_labs", {})[key] = labs.get(key)
    return snapshot


def missing_pregnancy_context_note(patient: dict | None) -> str | None:
    if is_pregnant(patient):
        return None
    return MISSING_PREGNANCY_NOTE
