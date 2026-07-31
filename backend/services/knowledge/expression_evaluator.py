"""Generic expression-tree evaluator for StructuredCriterion applicability."""

from __future__ import annotations

from typing import Any

from backend.models.structured_criterion import CriterionExpression


def _fact_values(patient_facts: dict[str, Any], fact_type: str, code: str | None = None) -> list[Any]:
    bucket = patient_facts.get(fact_type) or []
    if not isinstance(bucket, list):
        bucket = [bucket]
    values: list[Any] = []
    for item in bucket:
        if not isinstance(item, dict):
            values.append(item)
            continue
        if code and item.get("code") and str(item["code"]).lower() != str(code).lower():
            continue
        if "value" in item:
            values.append(item["value"])
        elif "observedValue" in item:
            values.append(item["observedValue"])
        else:
            values.append(True)
    return values


def _normalize_comparison_value(fact_type: str | None, code: str | None, value: Any) -> Any:
    if fact_type == "demographic" and code == "sex":
        normalized = str(value).strip().lower()
        if normalized in {"m", "male"}:
            return "male"
        if normalized in {"f", "female"}:
            return "female"
    return value


def _compare(operator: str, left: Any, right: Any, *, fact_type: str | None = None, code: str | None = None) -> bool:
    left = _normalize_comparison_value(fact_type, code, left)
    right = _normalize_comparison_value(fact_type, code, right)
    try:
        if operator == "==":
            return left == right
        if operator == "in":
            if isinstance(right, (list, tuple, set)):
                return left in right
            return left == right
        left_num = float(left)
        right_num = float(right)
        if operator == "<":
            return left_num < right_num
        if operator == "<=":
            return left_num <= right_num
        if operator == ">":
            return left_num > right_num
        if operator == ">=":
            return left_num >= right_num
    except (TypeError, ValueError):
        if operator == "contains":
            return str(right).lower() in str(left).lower()
        if operator == "==":
            return str(left).lower() == str(right).lower()
    if operator == "contains":
        return str(right).lower() in str(left).lower()
    return False


def evaluate_expression(expression: CriterionExpression, patient_facts: dict[str, Any]) -> bool:
    kind = expression.kind
    if kind == "all":
        return all(evaluate_expression(item, patient_facts) for item in expression.expressions)
    if kind == "any":
        return any(evaluate_expression(item, patient_facts) for item in expression.expressions)
    if kind == "not":
        if expression.expression is None:
            return False
        return not evaluate_expression(expression.expression, patient_facts)
    if kind == "presence":
        values = _fact_values(patient_facts, expression.factType or "", expression.code)
        present = bool(values)
        expected = bool(expression.expected)
        return present if expected else not present
    if kind == "comparison":
        values = _fact_values(patient_facts, expression.factType or "", expression.code)
        if not values:
            return False
        return any(
            _compare(
                expression.operator or "==",
                value,
                expression.value,
                fact_type=expression.factType,
                code=expression.code,
            )
            for value in values
        )
    return False
