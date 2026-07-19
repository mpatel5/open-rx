"""Frontend-oriented clinical intelligence payload."""

from __future__ import annotations

from backend.services.reports.knowledge_graph_export import export_knowledge_graph
from backend.services.reports.recommendation_engine import build_recommendation_registry
from backend.services.reports.registry_enrichment import build_task_management
from backend.services.reports.monitoring_score import compute_monitoring_score
from backend.services.reports.mos_product import enrich_mos_payload
from backend.services.reports.report_layers import build_report_layers


def _normalize_token(name: str | None) -> str:
    return (name or "").strip().lower().split()[0] if name else ""


def _build_arbitration(registry: dict) -> dict:
    from backend.services.findings.arbitration import build_arbitration_report

    return build_arbitration_report(
        medication_dispositions=registry.get("medication_dispositions") or [],
    )


def _slim_patient(patient: dict | None) -> dict:
    patient = patient or {}
    labs = patient.get("labs") or {}
    return {
        "age": patient.get("age"),
        "sex": patient.get("sex"),
        "conditions": list(patient.get("conditions") or []),
        "allergies": list(patient.get("allergies") or []),
        "labs": {
            key: labs.get(key)
            for key in ("egfr", "creatinine", "potassium", "hba1c", "inr")
            if labs.get(key) is not None
        },
        "pregnant": patient.get("pregnant"),
        "breastfeeding": patient.get("breastfeeding"),
    }


def _medication_entries(
    medications: list[dict] | None,
    registry: dict,
    recommended_regimen: dict | None,
) -> list[dict]:
    by_token: dict[str, dict] = {}
    for med in medications or []:
        generic = _normalize_token(med.get("generic_name") or med.get("raw_name"))
        if not generic:
            continue
        by_token[generic] = {
            "name": med.get("raw_name") or med.get("generic_name") or generic.title(),
            "generic": generic,
            "dose": med.get("dose") or med.get("sig"),
            "status": "current",
            "recommendation_ids": [],
        }

    for row in (recommended_regimen or {}).get("regimen_plan") or []:
        generic = _normalize_token(row.get("medication"))
        rec_id = (registry.get("by_medication") or {}).get(generic)
        if generic in by_token and rec_id:
            by_token[generic]["recommendation_ids"].append(rec_id)
        elif generic and rec_id:
            by_token[generic] = {
                "name": row.get("medication") or generic.title(),
                "generic": generic,
                "dose": row.get("current_dose"),
                "status": "current",
                "recommendation_ids": [rec_id],
            }

    return list(by_token.values())


def _monitoring_entries(registry: dict) -> list[dict]:
    return [
        {
            "id": item["id"],
            "title": item.get("title"),
            "priority": item.get("priority"),
            "urgency": item.get("urgency"),
            "depends_on": item.get("depends_on") or [],
            "monitoring": item.get("monitoring") or [],
            "reason": item.get("reason"),
        }
        for item in registry.get("recommendations") or []
        if item.get("type") == "monitoring"
    ]


def _timeline_json(registry: dict) -> dict[str, list[dict]]:
    buckets: dict[str, list[dict]] = {"day0": [], "week1": [], "month3": []}
    for item in registry.get("recommendations") or []:
        bucket = item.get("timeline_bucket") or "week1"
        if bucket not in buckets:
            bucket = "week1"
        buckets[bucket].append({
            "recommendation_id": item.get("id"),
            "title": item.get("title"),
            "priority": item.get("priority"),
            "urgency": item.get("urgency"),
            "type": item.get("type"),
            "summary": item.get("action", {}).get("display") or item.get("title"),
        })
    return buckets


def build_mos_chart_data(
    optimization_report: dict | None,
    *,
    optimization_projection: dict | None = None,
    recommendation_registry: dict | None = None,
    patient: dict | None = None,
    lab_assessment: dict | None = None,
    visit_date: str | None = None,
) -> dict:
    report = optimization_report or {}
    projection = (optimization_projection or {}).get("projected") or {}
    components = dict(report.get("component_scores") or {})
    projected_components = projection.get("component_scores") or {}
    if projected_components:
        components = projected_components

    safety = float(components.get("safety") or 0)
    cost = float(components.get("cost") or 0)
    pill = float(components.get("pill_burden") or 0)
    safety_pts = round(safety * 0.50, 1)
    cost_pts = round(cost * 0.25, 1)
    pill_pts = round(pill * 0.25, 1)

    safety_details = report.get("safety_details") or {}
    guideline_gaps = int(safety_details.get("guideline_gaps") or 0)
    monitoring_burden = (recommendation_registry or {}).get("monitoring_score") or compute_monitoring_score(
        recommendation_registry,
        patient=patient,
        lab_assessment=lab_assessment,
        visit_date=visit_date,
    )
    monitoring_subscore = float(monitoring_burden.get("score") or 0)
    guideline_pts = round(max(0.0, 15.0 - min(guideline_gaps * 2.5, 15.0)), 1)
    monitoring_pts = float(monitoring_burden.get("mos_points") or round(monitoring_subscore * 0.10, 1))

    overall = round(
        projection.get("overall_score")
        or report.get("overall_score")
        or (safety_pts + cost_pts + pill_pts),
        1,
    )

    return {
        "score": overall,
        "projected_score": projection.get("overall_score"),
        "components": {
            "Safety": safety_pts,
            "Cost": cost_pts,
            "PillBurden": pill_pts,
            "Guidelines": guideline_pts,
            "Monitoring": monitoring_pts,
        },
        "subscores": {
            "safety": safety,
            "cost": cost,
            "pill_burden": pill,
            "monitoring": monitoring_subscore,
        },
        "monitoring_burden": monitoring_burden,
        "weights": {
            "Safety": 0.50,
            "Cost": 0.25,
            "PillBurden": 0.25,
        },
    }


def build_clinical_payload(
    *,
    patient: dict | None = None,
    medications: list[dict] | None = None,
    recommended_regimen: dict | None = None,
    interaction_catalog: dict | None = None,
    monitoring_care_plan: dict | None = None,
    optimization_report: dict | None = None,
    optimization_projection: dict | None = None,
    lab_assessment: dict | None = None,
    recommendation_registry: dict | None = None,
) -> dict:
    """Assemble interactive JSON for frontend consumers."""
    registry = recommendation_registry or build_recommendation_registry(
        recommended_regimen=recommended_regimen,
        interaction_catalog=interaction_catalog,
        patient=patient,
        monitoring_care_plan=monitoring_care_plan,
    )
    global_graph = (recommended_regimen or {}).get("global_reasoning_graph") or {}

    conditions = list((patient or {}).get("conditions") or [])
    renal = (lab_assessment or {}).get("renal_function") or {}
    if renal.get("ckd_stage") and not any("ckd" in str(item).lower() for item in conditions):
        conditions.append(f"CKD stage {renal['ckd_stage']}")

    from backend.services.data_availability import (
        build_consistency_report,
        build_data_completeness_report,
    )

    data_completeness = build_data_completeness_report(medications, patient, lab_assessment)
    data_consistency = build_consistency_report(medications, patient, lab_assessment)

    mos = enrich_mos_payload(
        build_mos_chart_data(
            optimization_report,
            optimization_projection=optimization_projection,
            recommendation_registry=recommendation_registry,
            patient=patient,
            lab_assessment=lab_assessment,
            visit_date=(recommendation_registry or {}).get("visit_date"),
        ),
        patient=patient,
        visit_date=(recommendation_registry or {}).get("visit_date"),
        prior_history=(patient or {}).get("mos_history"),
        data_completeness=data_completeness,
    )

    payload = {
        "patient": _slim_patient(patient),
        "conditions": conditions,
        "medications": _medication_entries(medications, registry, recommended_regimen),
        "recommendations": registry.get("recommendations") or [],
        "recommendation_index": registry.get("by_id") or {},
        "medication_status": registry.get("medication_status") or [],
        "medication_dispositions": registry.get("medication_dispositions") or [],
        "monitoring": _monitoring_entries(registry),
        "timeline": _timeline_json(registry),
        "knowledge_graph": registry.get("knowledge_graph") or export_knowledge_graph(
            global_graph,
            recommendations=registry.get("recommendations"),
        ),
        "mos": mos,
        "data_completeness": data_completeness,
        "data_consistency": data_consistency,
        "arbitration": _build_arbitration(registry),
        "task_management": (recommendation_registry or {}).get("task_management")
        or build_task_management(recommendation_registry),
    }
    payload["report_layers"] = build_report_layers(registry=registry, clinical_payload=payload)
    return payload
