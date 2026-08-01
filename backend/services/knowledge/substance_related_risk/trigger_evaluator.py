"""Evaluate source-defined trigger_expression trees for substance-related risk."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.models.structured_criterion import CriterionExpression
from backend.services.knowledge.expression_evaluator import evaluate_expression
from backend.services.knowledge.substance_related_risk.exposure_normalizer import NormalizedExposure
from backend.services.knowledge.substance_related_risk.terminology_registry import (
    TerminologyRegistry,
    dedupe_exposures_by_identity,
)


@dataclass
class TriggerMatchResult:
    matched: bool
    matched_exposures: list[NormalizedExposure] = field(default_factory=list)
    matched_groups: dict[str, list[NormalizedExposure]] = field(default_factory=dict)
    details: list[dict[str, Any]] = field(default_factory=list)


def _evaluate_entity_group_clause(
    clause: dict[str, Any],
    *,
    exposures: list[NormalizedExposure],
    terminology_registry: TerminologyRegistry,
) -> tuple[bool, list[NormalizedExposure], dict[str, Any]]:
    entity_group_ref = str(clause.get("entity_group_ref") or "").strip()
    minimum_matches = int(clause.get("minimum_matches") or 1)
    matched = terminology_registry.matched_exposures_for_group(exposures, entity_group_ref)
    return len(matched) >= minimum_matches, matched, {
        "entity_group_ref": entity_group_ref,
        "minimum_matches": minimum_matches,
        "matched_count": len(matched),
    }


def _evaluate_trigger_node(
    node: dict[str, Any],
    *,
    exposures: list[NormalizedExposure],
    terminology_registry: TerminologyRegistry,
    patient_facts: dict[str, Any],
) -> TriggerMatchResult:
    if not isinstance(node, dict):
        return TriggerMatchResult(matched=False)

    if "entity_group_ref" in node:
        ok, matched, detail = _evaluate_entity_group_clause(
            node,
            exposures=exposures,
            terminology_registry=terminology_registry,
        )
        return TriggerMatchResult(
            matched=ok,
            matched_exposures=matched,
            matched_groups={detail["entity_group_ref"]: matched} if ok else {},
            details=[detail],
        )

    if "all" in node:
        children = node.get("all") or []
        combined = TriggerMatchResult(matched=True)
        for child in children:
            if isinstance(child, dict) and child.get("kind"):
                expression = CriterionExpression.from_dict(child)
                if not evaluate_expression(expression, patient_facts):
                    return TriggerMatchResult(matched=False)
                combined.details.append({"applicability": child, "matched": True})
                continue
            result = _evaluate_trigger_node(
                child,
                exposures=exposures,
                terminology_registry=terminology_registry,
                patient_facts=patient_facts,
            )
            if not result.matched:
                return TriggerMatchResult(matched=False)
            combined.matched_exposures.extend(result.matched_exposures)
            combined.matched_groups.update(result.matched_groups)
            combined.details.extend(result.details)
        combined.matched_exposures = dedupe_exposures_by_identity(combined.matched_exposures)
        return combined

    if "any" in node:
        children = node.get("any") or []
        for child in children:
            result = _evaluate_trigger_node(
                child,
                exposures=exposures,
                terminology_registry=terminology_registry,
                patient_facts=patient_facts,
            )
            if result.matched:
                return result
        return TriggerMatchResult(matched=False)

    if node.get("kind"):
        expression = CriterionExpression.from_dict(node)
        return TriggerMatchResult(
            matched=evaluate_expression(expression, patient_facts),
            details=[{"applicability": node, "matched": evaluate_expression(expression, patient_facts)}],
        )

    return TriggerMatchResult(matched=False)


def evaluate_trigger_expression(
    trigger_expression: dict[str, Any] | None,
    *,
    exposures: list[NormalizedExposure],
    terminology_registry: TerminologyRegistry,
    patient_facts: dict[str, Any],
) -> TriggerMatchResult:
    if not trigger_expression:
        return TriggerMatchResult(matched=False)
    return _evaluate_trigger_node(
        trigger_expression,
        exposures=exposures,
        terminology_registry=terminology_registry,
        patient_facts=patient_facts,
    )


def _dedupe_exposures(exposures: list[NormalizedExposure]) -> list[NormalizedExposure]:
    seen: set[str] = set()
    unique: list[NormalizedExposure] = []
    for exposure in exposures:
        if exposure.exposure_id in seen:
            continue
        seen.add(exposure.exposure_id)
        unique.append(exposure)
    return unique
