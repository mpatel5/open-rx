"""Generic screening engine — instrument-agnostic scoring and interpretation."""

from __future__ import annotations

from typing import Any

from backend.models.structured_criterion import CriterionExpression
from backend.services.knowledge.expression_evaluator import evaluate_expression
from backend.services.knowledge.sources.models import ScreeningInstrument

FORBIDDEN_RESULT_KINDS = frozenset({
    "diagnosis",
    "substance_use_disorder",
    "addiction",
})


class ScreeningEngine:
    def evaluate(
        self,
        *,
        instrument: ScreeningInstrument,
        responses: dict[str, Any],
        patient_facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if instrument.emits_diagnosis:
            raise ValueError("screening_instrument_emits_diagnosis")

        if instrument.population_expression:
            expression = CriterionExpression.from_dict(instrument.population_expression)
            if not evaluate_expression(expression, patient_facts or {}):
                return {
                    "instrument_id": instrument.instrument_id,
                    "result_kind": "not_applicable",
                    "emits_diagnosis": False,
                }

        visible_questions = self._visible_questions(instrument, responses)
        score = self._score(instrument, responses, visible_questions)
        interpretation = self._interpret(instrument, score)
        if interpretation and interpretation.get("result_kind") in FORBIDDEN_RESULT_KINDS:
            raise ValueError("screening_interpretation_cannot_be_diagnosis")

        return {
            "instrument_id": instrument.instrument_id,
            "instrument_version": instrument.version,
            "result_kind": "validated_screening_result",
            "score": score,
            "interpretation": interpretation,
            "answered_questions": [
                {"question_id": question_id, "response": responses.get(question_id)}
                for question_id in visible_questions
                if question_id in responses
            ],
            "source_refs": list(instrument.source_refs),
            "license_status": instrument.license_status,
            "emits_diagnosis": False,
        }

    def _visible_questions(
        self,
        instrument: ScreeningInstrument,
        responses: dict[str, Any],
    ) -> list[str]:
        visible = [str(question.get("question_id") or "") for question in instrument.questions]
        visible = [question_id for question_id in visible if question_id]
        for rule in instrument.branching_rules:
            when = rule.get("when") or {}
            if not isinstance(when, dict):
                continue
            question_id = str(when.get("question_id") or "")
            expected = when.get("response")
            if question_id and responses.get(question_id) == expected:
                for follow_up in rule.get("show_questions") or []:
                    follow_up_id = str(follow_up)
                    if follow_up_id and follow_up_id not in visible:
                        visible.append(follow_up_id)
        return visible

    def _score(
        self,
        instrument: ScreeningInstrument,
        responses: dict[str, Any],
        visible_questions: list[str],
    ) -> int | dict[str, int]:
        scoring_rules = instrument.scoring_rules or {}
        dimensions = scoring_rules.get("dimensions")
        if isinstance(dimensions, list) and dimensions:
            scores: dict[str, int] = {}
            for dimension in dimensions:
                dimension_id = str(dimension.get("dimension_id") or "")
                scores[dimension_id] = self._score_dimension(
                    dimension,
                    responses,
                    visible_questions,
                )
            return scores

        total = 0
        for rule in scoring_rules.get("items") or []:
            question_id = str(rule.get("question_id") or "")
            if question_id not in visible_questions:
                continue
            if responses.get(question_id) == rule.get("response"):
                total += int(rule.get("points") or 0)
        for calc in scoring_rules.get("calculations") or []:
            if calc.get("operation") == "sum_items":
                continue
        return total

    def _score_dimension(
        self,
        dimension: dict[str, Any],
        responses: dict[str, Any],
        visible_questions: list[str],
    ) -> int:
        total = 0
        for rule in dimension.get("items") or []:
            question_id = str(rule.get("question_id") or "")
            if question_id not in visible_questions:
                continue
            if responses.get(question_id) == rule.get("response"):
                total += int(rule.get("points") or 0)
        return total

    def _interpret(
        self,
        instrument: ScreeningInstrument,
        score: int | dict[str, int],
    ) -> dict[str, Any] | None:
        for rule in instrument.interpretation_rules:
            when = rule.get("when") or {}
            minimum = when.get("minimum_score")
            maximum = when.get("maximum_score")
            if isinstance(score, dict):
                dimension_id = when.get("dimension_id")
                if not dimension_id:
                    continue
                score_value = int(score.get(str(dimension_id)) or 0)
            else:
                score_value = int(score)
            if minimum is not None and score_value < int(minimum):
                continue
            if maximum is not None and score_value > int(maximum):
                continue
            return {
                "band_id": rule.get("band_id"),
                "label": rule.get("label"),
                "follow_up_action_refs": list(rule.get("follow_up_action_refs") or []),
                "result_kind": rule.get("result_kind") or "validated_screening_result",
            }
        return None
