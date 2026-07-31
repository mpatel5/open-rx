"""
Neutral lactation context utilities for Clinical Intelligence.

Breastfeeding status, infant-age fields when present, and missing-context detection.
No finding emission.
"""

from __future__ import annotations

from backend.services.knowledge.lactation_catalog import missing_breastfeeding_note

__all__ = [
    "is_breastfeeding_active",
    "lactation_context_snapshot",
    "missing_breastfeeding_context_note",
]


def is_breastfeeding_active(patient: dict | None) -> bool:
    return bool((patient or {}).get("breastfeeding"))


def lactation_context_snapshot(patient: dict | None) -> dict:
    patient = patient or {}
    snapshot = {
        "breastfeeding": patient.get("breastfeeding"),
        "pregnancy_trimester": patient.get("pregnancy_trimester"),
    }
    for key in ("infant_age_weeks", "infant_age_months", "postpartum_weeks"):
        if patient.get(key) is not None:
            snapshot[key] = patient.get(key)
    return snapshot


def missing_breastfeeding_context_note(patient: dict | None) -> str | None:
    if is_breastfeeding_active(patient):
        return None
    return missing_breastfeeding_note()
