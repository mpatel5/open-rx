"""Hepatic dose adjustment stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.hepatic_dosing import evaluate_hepatic_dose_findings


def run_hepatic_dosing_stage(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
) -> tuple[list[Finding], dict[str, Any], dict[str, Any]]:
    return evaluate_hepatic_dose_findings(patient=patient, medications=medications)
