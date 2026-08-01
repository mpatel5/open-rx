"""Evaluate governed screening instruments without emitting diagnoses."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.sources.models import ScreeningInstrument
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.substance_related_risk.registry import SubstanceRiskRegistry


def _instrument_from_snapshot_record(record: dict[str, Any]) -> ScreeningInstrument:
    return ScreeningInstrument(
        instrument_id=str(record.get("instrument_id") or record.get("id") or ""),
        version=str(record.get("version") or ""),
        title=str(record.get("title") or ""),
        source_refs=list(record.get("source_refs") or record.get("evidence_refs") or []),
        review_status=record.get("review_status") or "needs_review",
        active=bool(record.get("active")),
        license_status=str(record.get("license_status") or "pending_review"),
        population_expression=dict(record.get("population_expression") or {}),
        questions=list(record.get("questions") or []),
        branching_rules=list(record.get("branching_rules") or []),
        scoring_rules=dict(record.get("scoring_rules") or {}),
        interpretation_rules=list(record.get("interpretation_rules") or []),
        emits_diagnosis=bool(record.get("emits_diagnosis")),
    )


def evaluate_screening_instruments(
    *,
    responses: dict[str, Any],
    registry: SubstanceRiskRegistry,
    patient_facts: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Return validated screening results — never substance use disorder diagnoses."""
    engine = ScreeningEngine()
    results: list[dict[str, Any]] = []
    for record in registry.screening_instruments:
        instrument = _instrument_from_snapshot_record(record)
        result = engine.evaluate(
            instrument=instrument,
            responses=responses,
            patient_facts=patient_facts,
        )
        result["snapshot_id"] = registry.snapshot.snapshot_id
        results.append(result)
    return results
