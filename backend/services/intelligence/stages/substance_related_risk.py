"""Substance-related risk stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.substance_related_risk import (
    evaluate_substance_related_risk_findings,
)


def run_substance_related_risk_stage(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    return evaluate_substance_related_risk_findings(
        patient=patient,
        medications=medications,
        risk_calculators=risk_calculators,
    )
