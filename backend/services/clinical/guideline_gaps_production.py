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
    build_af_shadow_parity_report,
    build_hyperkalemia_shadow_runtime_metadata,
    evaluate_governed_af_guideline_gap_findings,
    evaluate_governed_hyperkalemia_guideline_findings,
    governed_af_parity_enabled,
    governed_af_runtime_available,
    governed_af_runtime_enabled,
    governed_hyperkalemia_runtime_available,
    governed_hyperkalemia_shadow_enabled,
    merge_governed_af_runtime_findings,
    _catalog_af_findings,
    _catalog_hyperkalemia_findings,
)
from backend.services.knowledge.guideline_parity import AF_ANTICOAGULATION_GAP_RULE_ID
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

    findings = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators=risk_calculators,
        guideline_recommendations=guideline_recommendations,
        guideline_routes=guideline_routes,
        guideline_evidence=guideline_evidence,
        skip_rule_ids=(
            {AF_ANTICOAGULATION_GAP_RULE_ID}
            if governed_af_runtime_enabled() and governed_af_runtime_available()
            else None
        ),
    )

    governed_runtime: dict[str, Any] = {"enabled": False}
    snapshot = active_knowledge_snapshot()
    if governed_af_runtime_enabled() and governed_af_runtime_available(snapshot):
        governed_af_findings = evaluate_governed_af_guideline_gap_findings(
            patient=patient,
            medications=medications,
            snapshot=snapshot,
            risk_calculators=risk_calculators,
        )
        findings, governed_runtime = merge_governed_af_runtime_findings(
            catalog_findings=findings,
            governed_findings=governed_af_findings,
        )
        if governed_af_parity_enabled():
            catalog_af_findings = _catalog_af_findings(
                medications=medications,
                patient=patient,
                conditions=conditions,
                active_route_ids=route_ids,
                risk_calculators=risk_calculators,
                guideline_recommendations=guideline_recommendations,
                guideline_routes=guideline_routes,
                guideline_evidence=guideline_evidence,
            )
            governed_runtime["shadow_parity"] = build_af_shadow_parity_report(
                catalog_findings=catalog_af_findings,
                governed_findings=governed_af_findings,
            )
    elif governed_af_runtime_available(snapshot):
        governed_runtime = {
            "enabled": False,
            "available": True,
            "authoritative_path": "catalog_fallback",
            "reason": "governed_runtime_not_enabled",
        }

    if governed_hyperkalemia_shadow_enabled() and governed_hyperkalemia_runtime_available(snapshot):
        governed_hyperkalemia_findings = evaluate_governed_hyperkalemia_guideline_findings(
            patient=patient,
            medications=medications,
            snapshot=snapshot,
            risk_calculators=risk_calculators,
        )
        catalog_hyperkalemia_findings = _catalog_hyperkalemia_findings(
            medications=medications,
            patient=patient,
            conditions=conditions,
            active_route_ids=route_ids,
            risk_calculators=risk_calculators,
            guideline_recommendations=guideline_recommendations,
            guideline_routes=guideline_routes,
            guideline_evidence=guideline_evidence,
        )
        governed_runtime["hyperkalemia_shadow"] = build_hyperkalemia_shadow_runtime_metadata(
            catalog_findings=catalog_hyperkalemia_findings,
            governed_findings=governed_hyperkalemia_findings,
        )
    elif governed_hyperkalemia_runtime_available(snapshot):
        governed_runtime["hyperkalemia_shadow"] = {
            "enabled": False,
            "available": True,
            "authoritative_path": "catalog",
            "reason": "shadow_not_enabled",
        }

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
