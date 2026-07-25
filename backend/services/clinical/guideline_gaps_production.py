"""Guideline gap production — route, retrieve, compare, and emit optimizer findings."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.evidence.guideline_recommendations import build_guideline_recommendations
from backend.services.evidence.guidelines_retriever import retrieve_for_patient
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules
from backend.services.optimization.therapeutic_alternatives import (
    attach_therapeutic_alternatives_to_guideline_findings,
)
from backend.services.knowledge.guideline_gaps_governed_runtime import (
    apply_registry_governed_runtime,
    catalog_skip_rule_ids_for_runtime,
)
from backend.services.knowledge.snapshot import active_knowledge_snapshot


@dataclass
class GuidelineGapsProductionResult:
    findings: list[dict[str, Any]] = field(default_factory=list)
    active_routes: list[dict[str, Any]] = field(default_factory=list)
    active_route_ids: set[str] = field(default_factory=set)
    guideline_evidence: list[dict[str, Any]] = field(default_factory=list)
    guideline_routes: list[dict[str, Any]] = field(default_factory=list)
    guideline_recommendations: dict[str, Any] = field(default_factory=dict)
    rag_routing_mode: str | None = None
    governed_runtime: dict[str, Any] = field(default_factory=dict)


def _patient_conditions(patient: dict[str, Any] | None) -> list[str]:
    patient = patient or {}
    return [item for item in (patient.get("conditions") or []) if item]


def build_guideline_gaps_production(
    medications: list[dict[str, Any]],
    patient: dict[str, Any] | None,
    *,
    conditions: list[str] | None = None,
    active_routes: list[dict[str, Any]] | None = None,
    risk_calculators: dict[str, Any] | None = None,
) -> GuidelineGapsProductionResult:
    """Resolve routes, retrieve guideline evidence, and evaluate optimizer rules."""
    patient = patient or {}
    conditions = conditions or _patient_conditions(patient)
    routes = list(active_routes or resolve_active_routes(conditions, patient))
    route_ids = {route["route_id"] for route in routes}

    guideline_evidence: list[dict[str, Any]] = []
    guideline_routes: list[dict[str, Any]] = []
    rag_routing_mode: str | None = None
    guideline_recommendations: dict[str, Any] = {
        "recommendation_count": 0,
        "recommendations": [],
        "by_route": {},
    }

    if medications and conditions:
        try:
            rag_result = retrieve_for_patient(
                medications,
                conditions,
                patient,
                active_routes=routes,
            )
            if isinstance(rag_result, dict):
                guideline_evidence = rag_result.get("guideline_evidence") or []
                guideline_routes = rag_result.get("routes") or []
                rag_routing_mode = rag_result.get("routing_mode")
            else:
                guideline_evidence = rag_result or []
            guideline_recommendations = build_guideline_recommendations(
                guideline_routes=guideline_routes,
                guideline_evidence=guideline_evidence,
                risk_calculators=risk_calculators,
                patient=patient,
            )
        except Exception as exc:
            error_text = str(exc)
            guideline_evidence = []
            if "403" in error_text or "forbidden" in error_text.lower():
                rag_routing_mode = "retrieval_unavailable"
            else:
                rag_routing_mode = "error"

    snapshot = active_knowledge_snapshot()
    skip_rule_ids = catalog_skip_rule_ids_for_runtime(snapshot=snapshot) or None

    findings = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators=risk_calculators,
        guideline_recommendations=guideline_recommendations,
        guideline_routes=guideline_routes,
        guideline_evidence=guideline_evidence,
        skip_rule_ids=skip_rule_ids,
    )

    governed_runtime: dict[str, Any] = {"enabled": False}
    findings, governed_runtime = apply_registry_governed_runtime(
        findings=findings,
        governed_runtime=governed_runtime,
        patient=patient,
        medications=medications,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators=risk_calculators,
        guideline_recommendations=guideline_recommendations,
        guideline_routes=guideline_routes,
        guideline_evidence=guideline_evidence,
        snapshot=snapshot,
    )

    attach_therapeutic_alternatives_to_guideline_findings(
        findings,
        medications=medications,
        patient=patient,
        egfr=(patient.get("labs") or {}).get("egfr"),
    )

    return GuidelineGapsProductionResult(
        findings=findings,
        active_routes=routes,
        active_route_ids=route_ids,
        guideline_evidence=guideline_evidence,
        guideline_routes=guideline_routes,
        guideline_recommendations=guideline_recommendations,
        rag_routing_mode=rag_routing_mode,
        governed_runtime=governed_runtime,
    )
