"""Generic intervention pathway evaluator."""

from __future__ import annotations

from typing import Any

from backend.models.structured_criterion import CriterionExpression
from backend.services.knowledge.expression_evaluator import evaluate_expression
from backend.services.knowledge.sources.models import InterventionPathway
from backend.services.knowledge.sources.pathways.resource_provider import (
    ConfigurableResourceProvider,
    ReferralResourceProvider,
)


class PathwayEvaluator:
    def __init__(self, resource_provider: ReferralResourceProvider | None = None) -> None:
        self.resource_provider = resource_provider or ConfigurableResourceProvider()
    def evaluate(
        self,
        *,
        pathway: InterventionPathway,
        context: dict[str, Any],
        patient_facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not pathway.source_refs:
            raise ValueError("intervention_pathway_missing_source_provenance")
        if pathway.entry_conditions:
            expression = CriterionExpression.from_dict(pathway.entry_conditions)
            if not evaluate_expression(expression, {**(patient_facts or {}), **context}):
                return {
                    "pathway_id": pathway.pathway_id,
                    "eligible": False,
                    "steps": [],
                    "audit": [],
                }

        applicable_steps: list[dict[str, Any]] = []
        audit: list[dict[str, Any]] = []
        for step in pathway.steps:
            applicability = step.get("applicability_expression") or {}
            if applicability:
                expression = CriterionExpression.from_dict(applicability)
                facts = {**(patient_facts or {}), **context}
                if not evaluate_expression(expression, facts):
                    continue
            applicable_steps.append(step)
            audit.append({
                "step_id": step.get("step_id"),
                "step_type": step.get("step_type"),
                "requires_clinician_review": bool(step.get("requires_clinician_review", True)),
                "action_refs": list(step.get("action_refs") or []),
                "content_refs": list(step.get("content_refs") or []),
                "resource_provider_ref": step.get("resource_provider_ref"),
                "referral_resources": self.resource_provider.resolve_resources(
                    provider_ref=str(step.get("resource_provider_ref") or ""),
                    context={**(patient_facts or {}), **context},
                    patient_facts=patient_facts,
                ),
            })

        return {
            "pathway_id": pathway.pathway_id,
            "pathway_version": pathway.version,
            "eligible": True,
            "steps": applicable_steps,
            "audit": audit,
            "source_refs": list(pathway.source_refs),
        }
