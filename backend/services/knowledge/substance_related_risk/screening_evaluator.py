"""Evaluate governed screening instruments without emitting diagnoses."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.substance_related_risk.registry import SubstanceRiskRegistry


def evaluate_screening_instruments(
    *,
    responses: dict[str, Any],
    registry: SubstanceRiskRegistry,
) -> list[dict[str, Any]]:
    """Return validated screening results — never substance use disorder diagnoses."""
    results: list[dict[str, Any]] = []
    for instrument in registry.screening_instruments:
        instrument_id = str(instrument.get("instrument_id") or instrument.get("id") or "")
        questions = instrument.get("questions") or []
        scoring_rules = instrument.get("scoring_rules") or {}
        score = 0
        answered: list[dict[str, Any]] = []
        for question in questions:
            question_id = str(question.get("question_id") or "")
            response = responses.get(question_id)
            if response is None:
                continue
            answered.append({"question_id": question_id, "response": response})
            for rule in scoring_rules.get("items") or []:
                if rule.get("question_id") == question_id and rule.get("response") == response:
                    score += int(rule.get("points") or 0)

        band = _score_band(score, scoring_rules.get("bands") or [])
        results.append({
            "instrument_id": instrument_id,
            "result_kind": "validated_screening_result",
            "score": score,
            "risk_band": band,
            "answered_questions": answered,
            "evidence_refs": list(instrument.get("evidence_refs") or []),
            "snapshot_id": registry.snapshot.snapshot_id,
            "emits_diagnosis": False,
        })
    return results


def _score_band(score: int, bands: list[dict[str, Any]]) -> str | None:
    for band in bands:
        minimum = int(band.get("minimum_score") or 0)
        maximum = band.get("maximum_score")
        if maximum is not None and score > int(maximum):
            continue
        if score >= minimum:
            return str(band.get("label") or band.get("band_id") or "")
    return None
