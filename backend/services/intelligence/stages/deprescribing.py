"""Deprescribing stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.deprescribing import evaluate_deprescribing_findings


def run_deprescribing_stage(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    upstream_findings: list[Finding] | None = None,
    duplicate_therapy_report: dict[str, Any] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    return evaluate_deprescribing_findings(
        patient=patient,
        medications=medications,
        upstream_findings=upstream_findings,
        duplicate_therapy_report=duplicate_therapy_report,
        risk_calculators=risk_calculators,
    )
