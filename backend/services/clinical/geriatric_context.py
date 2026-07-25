"""Neutral geriatric context utilities for Clinical Intelligence."""

from __future__ import annotations

from backend.services.knowledge.geriatric_rules import MIN_GERIATRIC_AGE

__all__ = [
    "geriatric_context_snapshot",
    "is_geriatric_patient",
    "patient_age",
]


def patient_age(patient: dict | None) -> int | None:
    age = (patient or {}).get("age")
    return int(age) if age is not None else None


def is_geriatric_patient(patient: dict | None) -> bool:
    age = patient_age(patient)
    return age is not None and age >= MIN_GERIATRIC_AGE


def geriatric_context_snapshot(patient: dict | None) -> dict:
    patient = patient or {}
    return {
        "age": patient.get("age"),
        "eligible": is_geriatric_patient(patient),
    }
