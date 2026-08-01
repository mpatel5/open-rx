"""Apply source-defined risk modifiers without embedding clinical rules."""

from __future__ import annotations

from typing import Any

from backend.models.structured_criterion import CriterionExpression
from backend.services.knowledge.expression_evaluator import evaluate_expression


def apply_risk_modifiers(
  modifiers: list[dict[str, Any]] | None,
  *,
  patient_facts: dict[str, Any],
  base_priority: str,
) -> tuple[str, list[dict[str, Any]]]:
    priority = base_priority
    applied: list[dict[str, Any]] = []
    for modifier in modifiers or []:
        if not isinstance(modifier, dict):
            continue
        condition = modifier.get("when")
        if isinstance(condition, dict):
            expression = CriterionExpression.from_dict(condition)
            if not evaluate_expression(expression, patient_facts):
                continue
        effect = modifier.get("effect") or {}
        priority_value = effect.get("priority")
        if priority_value:
            priority = str(priority_value)
        applied.append({
            "modifier_id": modifier.get("modifier_id"),
            "effect": effect,
            "evidence_refs": list(modifier.get("evidence_refs") or []),
        })
    return priority, applied
