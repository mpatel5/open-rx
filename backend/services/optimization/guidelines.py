"""
OpenRx Module: Guidelines (Clinical Adherence)

HARDCODED
----------
• Assessment-gap and catalog stat scaffolding

DYNAMIC
-------
• CPIC pharmacogenomics via override_engine / reference_db
• Renal dosing from FDA label engine

NOT ENABLED
-----------
• Bulk society PDF corpora ingestion (full ADA/ACC/KDIGO bundles not loaded)

CURATED
-------
• Guideline optimizer rules in data/reference/guideline_routes/guideline_optimizer_rules.json

RETRIEVED
---------
• Condition-routed guideline RAG via guidelines_retriever + guideline_routes.json
"""

from __future__ import annotations

from backend.reference_db import (
    API_ONLY_NOTE,
    clinical_catalog_stats,
    ensure_reference_db,
    load_assessment_gaps_catalog,
    load_guideline_optimizer_rules_catalog,
)
from backend.services.dosing import build_dose_adjustment_report
from backend.services.optimization.guideline_labs import check_lab_based_rules
from backend.services.optimization.deprescribing import evaluate_deprescribing_rules
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules
from backend.services.optimization.therapeutic_alternatives import (
    attach_therapeutic_alternatives_to_guideline_findings,
)
from backend.services.dosing.calculators import (
    calculate_ascvd_risk,
    enrich_patient_renal_labs,
    run_risk_calculators,
)
from backend.services.clinical.allergy_detection import _normalize

try:
    from backend.services.evidence.condition_router import resolve_active_routes
    from backend.services.evidence.guidelines_retriever import retrieve_for_patient
    from backend.services.evidence.guideline_recommendations import build_guideline_recommendations
    _RAG_AVAILABLE = True
except ImportError:
    _RAG_AVAILABLE = False


def _patient_conditions(patient: dict | None) -> list[str]:
    patient = patient or {}
    return [item for item in (patient.get("conditions") or []) if item]


def _append_finding(findings: list[dict], seen: set, finding: dict) -> None:
    key = (
        finding.get("rule_id"),
        finding.get("rule_type"),
        tuple(finding.get("matched_medications") or []),
        finding.get("matched_condition"),
        finding.get("medication"),
    )
    if key in seen:
        return
    seen.add(key)
    findings.append(finding)


def _assessment_gaps(patient: dict, conditions: list[str]) -> list[dict]:
    blob = " ".join(_normalize(c) for c in conditions)
    catalog = load_assessment_gaps_catalog()
    gaps: list[dict] = []
    for gap in catalog.get("gaps") or []:
        keywords = gap.get("condition_keywords") or []
        if not any(keyword in blob for keyword in keywords):
            continue
        gaps.append({
            "gap_id": gap.get("gap_id"),
            "topic": gap.get("topic"),
            "reason": gap.get("reason"),
            "recommendation": gap.get("recommendation"),
            "document_id": gap.get("document_id"),
            "source": gap.get("source") or (catalog.get("evidence_defaults") or {}).get("source"),
            "reference_url": gap.get("reference_url") or (catalog.get("evidence_defaults") or {}).get("reference_url"),
        })
    return gaps


def check_guideline_adherence(
    medications: list[dict],
    patient: dict | None = None,
    *,
    deprescribing_findings: list[dict] | None = None,
    risk_calculators: dict | None = None,
    ascvd_result: dict | None = None,
    dose_adjustment_report: dict | None = None,
    active_routes: list[dict] | None = None,
) -> dict:
    ensure_reference_db()

    patient = patient or {}
    conditions = _patient_conditions(patient)
    age = patient.get("age")

    if not conditions and not patient.get("pregnant") and age is None:
        return {
            "guideline_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "conditions_evaluated": 0,
            "catalog": clinical_catalog_stats(),
            "note": "No patient conditions documented; guideline checks were skipped.",
        }

    findings = []
    seen = set()

    for finding in check_lab_based_rules(medications, patient):
        _append_finding(findings, seen, finding)

    stats = clinical_catalog_stats()

    if risk_calculators is None or ascvd_result is None:
        patient = enrich_patient_renal_labs(patient)
        ascvd = ascvd_result if ascvd_result is not None else calculate_ascvd_risk(patient, medications)
        risk_calculators = risk_calculators or run_risk_calculators(patient, medications, ascvd_result=ascvd)
    else:
        ascvd = ascvd_result

    dose_report = dose_adjustment_report or build_dose_adjustment_report(
        medications,
        patient,
        ascvd_result=ascvd,
    )

    if active_routes is None:
        active_routes = resolve_active_routes(conditions, patient) if _RAG_AVAILABLE else []
    active_route_ids = {route["route_id"] for route in active_routes}

    # RAG: condition-routed guideline retrieval for this patient's conditions
    guideline_evidence = []
    guideline_routes = []
    rag_routing_mode = None
    guideline_recommendations = {"recommendation_count": 0, "recommendations": [], "by_route": {}}

    if _RAG_AVAILABLE and medications and conditions:
        try:
            rag_result = retrieve_for_patient(
                medications,
                conditions,
                patient,
                active_routes=active_routes,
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

    optimizer_findings = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=active_route_ids,
        risk_calculators=risk_calculators,
        guideline_recommendations=guideline_recommendations,
        guideline_routes=guideline_routes,
        guideline_evidence=guideline_evidence,
    )
    attach_therapeutic_alternatives_to_guideline_findings(
        optimizer_findings,
        medications=medications,
        patient=patient,
        egfr=(patient.get("labs") or {}).get("egfr"),
    )
    for finding in optimizer_findings:
        _append_finding(findings, seen, finding)

    if deprescribing_findings is not None:
        for finding in deprescribing_findings:
            _append_finding(findings, seen, finding)
    else:
        for finding in evaluate_deprescribing_rules(medications, patient, risk_calculators=risk_calculators):
            _append_finding(findings, seen, finding)

    severities = [item["severity"] for item in findings]
    overall = "none"
    if "high" in severities:
        overall = "high"
    elif "moderate" in severities:
        overall = "moderate"
    elif findings:
        overall = "low"

    return {
        "guideline_finding_count": len(findings),
        "overall_severity": overall,
        "findings": findings,
        "conditions_evaluated": len(conditions),
        "rules_loaded": stats["rule_count"],
        "catalog": stats,
        "risk_calculators": risk_calculators,
        "dose_adjustment_report": dose_report,
        "assessment_gaps": _assessment_gaps(patient, conditions),
        "coverage_note": API_ONLY_NOTE,
        "guideline_evidence": guideline_evidence,
        "guideline_routes": guideline_routes,
        "guideline_recommendations": guideline_recommendations,
        "rag_routing_mode": rag_routing_mode,
        "guideline_optimizer": {
            "status": "enabled" if findings else "no_findings",
            "rules_evaluated": len(load_guideline_optimizer_rules_catalog().get("rules") or []),
            "active_route_count": len(active_route_ids),
        },
    }
