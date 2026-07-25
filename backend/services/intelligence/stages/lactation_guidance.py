"""Lactation guidance stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.lactation_guidance import evaluate_lactation_guidance_findings


def run_lactation_guidance_stage(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    dailymed_cache: dict[str, Any] | None = None,
    label_sections_cache: dict[str, Any] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    return evaluate_lactation_guidance_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
