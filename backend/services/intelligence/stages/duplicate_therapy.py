"""Duplicate therapy stage — Clinical Intelligence sole producer."""

from __future__ import annotations

from typing import Any

from backend.services.intelligence.families.duplicate_therapy import evaluate_duplicate_therapy_report


def run_duplicate_therapy_stage(
    *,
    medications: list[dict[str, Any]],
) -> dict[str, Any]:
    return evaluate_duplicate_therapy_report(medications=medications)
