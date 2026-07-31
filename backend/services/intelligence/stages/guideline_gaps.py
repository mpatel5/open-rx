"""Guideline gaps stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.guideline_gaps import evaluate_guideline_gaps_findings


def run_guideline_gaps_stage(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    active_routes: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    return evaluate_guideline_gaps_findings(
        patient=patient,
        medications=medications,
        active_routes=active_routes,
        risk_calculators=risk_calculators,
    )
