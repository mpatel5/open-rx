"""Tests for generic sex-specific calculator expression evaluation."""

from __future__ import annotations

from backend.models.structured_criterion import CriterionExpression
from backend.services.knowledge.expression_evaluator import evaluate_expression
from backend.services.knowledge.ingestion.eligibility_expression_builder import (
    build_sex_specific_calculator_threshold_expression,
    extract_sex_specific_calculator_expression,
)


def _facts(*, sex: str | None = None, score: int | None = None):
    facts = {"demographic": [], "calculator": []}
    if sex is not None:
        facts["demographic"].append({"code": "sex", "value": sex})
    if score is not None:
        facts["calculator"].append({"code": "cha2ds2_vasc", "value": score})
    return facts


def test_extracts_both_source_thresholds_from_guideline_language():
    source = (
        "For patients with atrial fibrillation and a CHA2DS2-VASc score of 2 or greater in men, "
        "or 3 or greater in women, oral anticoagulation is recommended."
    )
    expression = extract_sex_specific_calculator_expression(source)
    assert expression is not None
    male_branch = expression["expressions"][0]["expressions"][1]
    female_branch = expression["expressions"][1]["expressions"][1]
    assert male_branch["value"] == 2
    assert female_branch["value"] == 3


def test_male_score_2_meets_expression_female_score_2_does_not():
    expression = CriterionExpression.from_dict(
        build_sex_specific_calculator_threshold_expression(
            calculator_code="cha2ds2_vasc",
            male_threshold=2,
            female_threshold=3,
        )
    )
    assert evaluate_expression(expression, _facts(sex="male", score=2)) is True
    assert evaluate_expression(expression, _facts(sex="male", score=1)) is False
    assert evaluate_expression(expression, _facts(sex="female", score=2)) is False
    assert evaluate_expression(expression, _facts(sex="female", score=3)) is True


def test_unknown_sex_or_missing_score_fails_expression():
    expression = CriterionExpression.from_dict(
        build_sex_specific_calculator_threshold_expression(
            calculator_code="cha2ds2_vasc",
            male_threshold=2,
            female_threshold=3,
        )
    )
    assert evaluate_expression(expression, _facts(sex=None, score=2)) is False
    assert evaluate_expression(expression, _facts(sex="female", score=None)) is False
