"""Infer stage — governed reasoning graph derivations."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Finding
from backend.models.finding_explanation import FindingExplanation
from backend.models.reasoning_graph import ReasoningGraph
from backend.services.intelligence.infer_graph import evaluate_infer_graph


def infer_findings(
    *,
    findings: list[Finding],
    patient_facts: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    reasoning_graph: ReasoningGraph | None = None,
) -> tuple[list[Finding], ReasoningGraph | None]:
    if not patient_facts and not medications:
        return list(findings), reasoning_graph

    inferred, graph = evaluate_infer_graph(
        findings=findings,
        patient_facts=patient_facts or {},
        medications=medications or [],
    )
    enriched = [_attach_infer_explanation(finding, graph) for finding in inferred]
    return enriched, graph


def _attach_infer_explanation(finding: Finding, graph: ReasoningGraph) -> Finding:
    if finding.engine != "clinical_intelligence_infer":
        return finding
    extra = dict(finding.extra or {})
    explanation = FindingExplanation(
        why=finding.rationale or finding.headline_value(),
        reasoning_graph_id=graph.graph_id,
        reasoning_steps=tuple(graph.step_labels()),
    )
    extra.update(explanation.to_extra())
    finding.extra = extra
    return finding
