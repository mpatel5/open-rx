"""Interaction stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.services.intelligence.families.interactions import evaluate_interaction_findings


def run_interaction_stage(
    *,
    medications: list[dict[str, Any]],
) -> tuple[list[Finding], dict[str, Any]]:
    return evaluate_interaction_findings(medications=medications)
