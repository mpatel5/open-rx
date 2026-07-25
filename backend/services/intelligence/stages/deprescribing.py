"""Deprescribing stage — Clinical Intelligence sole producer (wired, not yet active)."""

from __future__ import annotations

from typing import Any

from backend.services.intelligence.families.deprescribing import build_deprescribing_report


def run_deprescribing_stage(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return build_deprescribing_report(
        patient=patient,
        medications=medications,
        risk_calculators=risk_calculators,
    )
