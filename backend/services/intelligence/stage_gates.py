"""Stage gating — skip clinical engines when patient context makes them inapplicable."""

from __future__ import annotations

from backend.services.clinical.geriatric_context import is_geriatric_patient
from backend.services.data_availability.patient_data import (
    breastfeeding_status,
    pregnancy_applicable,
    pregnancy_status,
)


def should_run_lactation_stage(patient: dict | None) -> bool:
    """Breastfeeding checks apply only when lactation is possible or undocumented."""
    if not pregnancy_applicable(patient):
        return False
    return breastfeeding_status(patient) in {"breastfeeding", "unknown"}


def should_run_pregnancy_dosing_stage(patient: dict | None) -> bool:
    """Pregnancy dose rules apply when pregnancy is possible and not ruled out."""
    if not pregnancy_applicable(patient):
        return False
    return pregnancy_status(patient) != "not_pregnant"


def should_run_reproductive_safety_stage(patient: dict | None) -> bool:
    """Teratogen / pregnancy safety applies for patients of childbearing potential."""
    return pregnancy_applicable(patient)


def should_run_geriatric_stage(patient: dict | None) -> bool:
    return is_geriatric_patient(patient)
