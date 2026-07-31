"""Pregnancy dose adjustment stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.pregnancy_dosing import evaluate_pregnancy_dose_findings


def run_pregnancy_dosing_stage(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> tuple[list[Finding], dict[str, Any]]:
    return evaluate_pregnancy_dose_findings(patient=patient, medications=medications)
