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

SEX_SPECIFIC_ALCOHOL_DIMENSION = "alcohol"


def demographic_sex_value(patient_facts: dict[str, Any] | None) -> str | None:
    for fact in (patient_facts or {}).get("demographic") or []:
        if str(fact.get("code") or "") != "sex":
            continue
        value = str(fact.get("value") or "").strip().lower()
        return value or None
    return None


def sex_resolves_alcohol_items(patient_facts: dict[str, Any] | None) -> bool:
    return demographic_sex_value(patient_facts) in {"male", "female"}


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

        visible_questions = self._visible_questions(instrument, responses, patient_facts)
        score = self._score(instrument, responses, visible_questions)
        interpretation = self._interpret(instrument, score)
        interpretation = self._apply_incomplete_alcohol_if_needed(
            instrument=instrument,
            score=score if isinstance(score, dict) else None,
            interpretation=interpretation,
            patient_facts=patient_facts,
        )
        if interpretation and interpretation.get("result_kind") in FORBIDDEN_RESULT_KINDS:
            raise ValueError("screening_interpretation_cannot_be_diagnosis")

        return {
            "instrument_id": instrument.instrument_id,
            "instrument_version": instrument.version,
            "result_kind": "validated_screening_result",
            "result_type": "screening_result",
            "display_as_diagnosis": False,
            "requires_clinical_interpretation": True,
            "score": score,
            "interpretation": interpretation,
            "answered_questions": [
                {"question_id": question_id, "response": responses.get(question_id)}
                for question_id in visible_questions
                if question_id in responses
            ],
            "branching_history": self._branching_history(instrument, responses),
            "source_refs": list(instrument.source_refs),
            "license_status": instrument.license_status,
            "emits_diagnosis": False,
        }

    def _instrument_has_sex_specific_alcohol(self, instrument: ScreeningInstrument) -> bool:
        for question in instrument.questions:
            expression = question.get("visibility_expression") or {}
            blob = str(expression)
            if "sex" in blob and str(question.get("group_id") or "") == SEX_SPECIFIC_ALCOHOL_DIMENSION:
                return True
            if str(question.get("question_id") or "").startswith("taps1_alcohol_") or str(
                question.get("question_id") or ""
            ).startswith("taps2_alcohol_"):
                return True
        return False

    def _apply_incomplete_alcohol_if_needed(
        self,
        *,
        instrument: ScreeningInstrument,
        score: dict[str, int] | None,
        interpretation: dict[str, Any] | None,
        patient_facts: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Do not silently treat missing sex as alcohol score 0 / No Use."""
        if not score or SEX_SPECIFIC_ALCOHOL_DIMENSION not in score:
            return interpretation
        if not self._instrument_has_sex_specific_alcohol(instrument):
            return interpretation
        if sex_resolves_alcohol_items(patient_facts):
            return interpretation

        interpretation = dict(interpretation or {})
        by_dimension = dict(interpretation.get("by_dimension") or {})
        by_dimension[SEX_SPECIFIC_ALCOHOL_DIMENSION] = {
            "dimension_id": SEX_SPECIFIC_ALCOHOL_DIMENSION,
            "status": "incomplete",
            "label": "Not assessed",
            "result_kind": "incomplete_not_assessed",
            "reason": "sex_required_for_alcohol_item_selection",
            "score": None,
        }
        labels = [
            f"{dimension_id}: {detail.get('label')}"
            for dimension_id, detail in by_dimension.items()
            if detail.get("label")
        ]
        interpretation["by_dimension"] = by_dimension
        interpretation["label"] = "; ".join(labels)
        interpretation["source_defined_results"] = labels
        interpretation["result_kind"] = interpretation.get("result_kind") or "validated_screening_result"
        return interpretation

    def next_items(
        self,
        *,
        instrument: ScreeningInstrument,
        responses: dict[str, Any],
        patient_facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        visible_ids = self._visible_questions(instrument, responses, patient_facts)
        answered = {str(key) for key in responses.keys()}
        pending_ids = [question_id for question_id in visible_ids if question_id not in answered]
        question_by_id = {
            str(question.get("question_id") or ""): question
            for question in instrument.questions
            if str(question.get("question_id") or "")
        }
        items = [self._serialize_question(question_by_id[question_id]) for question_id in pending_ids]
        return {
            "items": items,
            "pending_count": len(pending_ids),
            "complete": not pending_ids,
            "current_stage": self._current_stage(instrument, visible_ids, pending_ids),
            "visible_question_ids": visible_ids,
        }

    def _serialize_question(self, question: dict[str, Any]) -> dict[str, Any]:
        return {
            "question_id": question.get("question_id"),
            "stage_id": question.get("stage_id"),
            "group_id": question.get("group_id"),
            "prompt": question.get("prompt"),
            "answer_options": list(question.get("answer_options") or []),
            "presentation": dict(question.get("presentation") or {}),
        }

    def _current_stage(
        self,
        instrument: ScreeningInstrument,
        visible_ids: list[str],
        pending_ids: list[str],
    ) -> str | None:
        question_id = pending_ids[0] if pending_ids else (visible_ids[-1] if visible_ids else None)
        if not question_id:
            return instrument.stages[0].get("stage_id") if instrument.stages else None
        for question in instrument.questions:
            if str(question.get("question_id") or "") == question_id:
                return question.get("stage_id")
        return None

    def _branching_history(
        self,
        instrument: ScreeningInstrument,
        responses: dict[str, Any],
    ) -> list[dict[str, Any]]:
        history: list[dict[str, Any]] = []
        for rule in instrument.branching_rules:
            when = rule.get("when") or {}
            question_id = str(when.get("question_id") or "")
            if not question_id or question_id not in responses:
                continue
            response_value = responses.get(question_id)
            matched = False
            if "response_not" in when:
                matched = response_value != when.get("response_not")
            elif "response" in when:
                matched = response_value == when.get("response")
            if matched:
                history.append(
                    {
                        "rule_id": rule.get("rule_id"),
                        "question_id": question_id,
                        "response": response_value,
                        "show_questions": list(rule.get("show_questions") or []),
                        "show_groups": list(rule.get("show_groups") or []),
                    }
                )
        return history

    def _question_passes_visibility(
        self,
        question: dict[str, Any],
        patient_facts: dict[str, Any] | None,
    ) -> bool:
        expression_payload = question.get("visibility_expression")
        if not expression_payload:
            return True
        expression = CriterionExpression.from_dict(expression_payload)
        return evaluate_expression(expression, patient_facts or {})

    def _question_visible_at_start(
        self,
        question: dict[str, Any],
        patient_facts: dict[str, Any] | None,
    ) -> bool:
        if question.get("initially_visible") is False:
            return False
        return self._question_passes_visibility(question, patient_facts)

    def _visible_questions(
        self,
        instrument: ScreeningInstrument,
        responses: dict[str, Any],
        patient_facts: dict[str, Any] | None = None,
    ) -> list[str]:
        question_by_id = {
            str(question.get("question_id") or ""): question
            for question in instrument.questions
            if str(question.get("question_id") or "")
        }
        visible = [
            str(question.get("question_id") or "")
            for question in instrument.questions
            if str(question.get("question_id") or "")
            and self._question_visible_at_start(question, patient_facts)
        ]

        def _reveal(question_id: str) -> None:
            qid = str(question_id or "")
            if not qid or qid in visible:
                return
            question = question_by_id.get(qid)
            if question is None:
                return
            if not self._question_passes_visibility(question, patient_facts):
                return
            visible.append(qid)

        for rule in instrument.branching_rules:
            when = rule.get("when") or {}
            if not isinstance(when, dict):
                continue
            question_id = str(when.get("question_id") or "")
            expected = when.get("response")
            response_value = responses.get(question_id)
            matched = False
            if "response_not" in when:
                matched = response_value is not None and response_value != when.get("response_not")
            elif expected is not None:
                matched = response_value == expected
            if question_id and matched:
                for follow_up in rule.get("show_questions") or []:
                    _reveal(str(follow_up))
                for group_id in rule.get("show_groups") or []:
                    for question in instrument.questions:
                        if str(question.get("group_id") or "") == str(group_id):
                            _reveal(str(question.get("question_id") or ""))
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
        if isinstance(score, dict):
            by_dimension: dict[str, Any] = {}
            labels: list[str] = []
            for dimension_id, score_value in score.items():
                matched = None
                for rule in instrument.interpretation_rules:
                    when = rule.get("when") or {}
                    if str(when.get("dimension_id") or "") != str(dimension_id):
                        continue
                    minimum = when.get("minimum_score")
                    maximum = when.get("maximum_score")
                    value = int(score_value or 0)
                    if minimum is not None and value < int(minimum):
                        continue
                    if maximum is not None and value > int(maximum):
                        continue
                    matched = {
                        "band_id": rule.get("band_id"),
                        "label": rule.get("label"),
                        "dimension_id": dimension_id,
                        "score": value,
                        "follow_up_action_refs": list(rule.get("follow_up_action_refs") or []),
                        "result_kind": rule.get("result_kind") or "validated_screening_result",
                    }
                    break
                if matched:
                    by_dimension[str(dimension_id)] = matched
                    if matched.get("label"):
                        labels.append(f"{dimension_id}: {matched.get('label')}")
            if not by_dimension:
                return None
            return {
                "result_kind": "validated_screening_result",
                "by_dimension": by_dimension,
                "label": "; ".join(labels),
                "source_defined_results": labels,
            }

        for rule in instrument.interpretation_rules:
            when = rule.get("when") or {}
            minimum = when.get("minimum_score")
            maximum = when.get("maximum_score")
            if isinstance(score, dict):
                continue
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
