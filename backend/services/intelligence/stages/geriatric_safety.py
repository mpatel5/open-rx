"""Geriatric safety stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.geriatric_safety import evaluate_geriatric_safety_findings


def run_geriatric_safety_stage(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dose_adjustment_report: dict[str, Any] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    return evaluate_geriatric_safety_findings(
        patient=patient,
        medications=medications,
        dose_adjustment_report=dose_adjustment_report,
        risk_calculators=risk_calculators,
    )
