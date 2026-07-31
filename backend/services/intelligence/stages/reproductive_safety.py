"""Reproductive safety stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.reproductive_safety import evaluate_reproductive_safety_findings


def run_reproductive_safety_stage(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    return evaluate_reproductive_safety_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
