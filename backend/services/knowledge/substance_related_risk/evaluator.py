"""Generic substance_related_risk criterion evaluator."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.structured_criterion import CriterionExpression
from backend.services.knowledge.expression_evaluator import evaluate_expression
from backend.services.knowledge.governed_evaluator import _patient_facts_from_context
from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot
from backend.services.knowledge.substance_related_risk.exposure_normalizer import normalize_exposures
from backend.services.knowledge.substance_related_risk.finding_emitter import emit_substance_risk_finding
from backend.services.knowledge.substance_related_risk.modifier_evaluator import apply_risk_modifiers
from backend.services.knowledge.substance_related_risk.registry import SubstanceRiskRegistry
from backend.services.knowledge.substance_related_risk.terminology_registry import TerminologyRegistry
from backend.services.knowledge.substance_related_risk.trigger_evaluator import evaluate_trigger_expression


def evaluate_substance_related_risk_criteria(
    *,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    snapshot: KnowledgeSnapshot | None = None,
    risk_calculators: dict[str, Any] | None = None,
    registry: SubstanceRiskRegistry | None = None,
) -> list[Finding]:
    snapshot = snapshot or active_knowledge_snapshot()
    registry = registry or SubstanceRiskRegistry.from_snapshot(snapshot)
    if registry is None or not registry.criteria:
        return []

    patient_facts = _patient_facts_from_context(patient, medications, risk_calculators)
    exposures = normalize_exposures(medications=medications, patient=patient)
    terminology_registry = TerminologyRegistry.from_snapshot_records(registry.entity_groups)
    findings: list[Finding] = []

    for criterion in registry.active_criteria():
        if str(criterion.get("knowledgeSnapshotId") or "") != registry.snapshot.snapshot_id:
            continue

        applicability = criterion.get("applicability") or {}
        if applicability:
            expression = CriterionExpression.from_dict(applicability)
            if not evaluate_expression(expression, patient_facts):
                continue

        trigger_expression = criterion.get("trigger_expression") or criterion.get("triggerExpression")
        trigger_result = evaluate_trigger_expression(
            trigger_expression,
            exposures=exposures,
            terminology_registry=terminology_registry,
            patient_facts=patient_facts,
        )
        if not trigger_result.matched:
            continue

        priority_block = criterion.get("priority") or {}
        base_priority = str(priority_block.get("value") or "moderate")
        priority, applied_modifiers = apply_risk_modifiers(
            criterion.get("risk_modifiers") or criterion.get("riskModifiers"),
            patient_facts=patient_facts,
            base_priority=base_priority,
        )
        finding = emit_substance_risk_finding(
            criterion=criterion,
            registry=registry,
            trigger_result=trigger_result,
            priority=priority,
            applied_modifiers=applied_modifiers,
            patient_facts=patient_facts,
        )
        if finding is not None:
            findings.append(finding)
    return findings
