"""
OpenRx Module: Public Report View

HARDCODED
----------
• Excerpt truncation limits (via clinical_text.py)
• Guideline optimization scaffold copy

DYNAMIC
-------
• DailyMed labels, FAERS summaries, calculator panel from live pipeline data

NOT ENABLED
-----------
• Guideline optimization (status reflects condition-routed RAG + optimizer findings)
"""

from backend.services.dosing.calculator_report import format_risk_calculator_panel
from backend.services.evidence.openfda import summarize_reactions_for_clinician
from backend.services.reports.clinical_text import truncate_excerpt
from backend.services.reports.hepatic_dosing import hepatic_dose_summary


def _label_confidence(match_score: int | float | None) -> str:
    if match_score is None:
        return "moderate"
    if match_score >= 80:
        return "high"
    if match_score >= 50:
        return "moderate"
    return "low"


def public_clinical_entry(
    med: dict,
    drug_name: str,
    label: dict | None,
    adverse_events_raw: list[dict],
    *,
    status: str,
    error: str | None = None,
) -> tuple[dict, dict | None]:
    """Return (public entry, developer detail entry)."""
    if status != "success" or not label:
        public = {
            "raw_name": med.get("raw_name"),
            "generic_name": drug_name,
            "rxcui": med.get("rxcui"),
            "status": status,
        }
        if error:
            public["error"] = error
        return public, None

    match_score = label.get("match_score")
    public = {
        "raw_name": med.get("raw_name"),
        "generic_name": drug_name,
        "rxcui": med.get("rxcui"),
        "status": status,
        "selected_label": {
            "title": label.get("title"),
            "source": "DailyMed",
            "confidence": _label_confidence(match_score),
        },
        "adverse_event_summary": summarize_reactions_for_clinician(adverse_events_raw),
    }

    detail = {
        "raw_name": med.get("raw_name"),
        "generic_name": drug_name,
        "setid": label.get("setid"),
        "published_date": label.get("published_date"),
        "match_score": match_score,
        "openfda_reactions_raw": adverse_events_raw,
    }
    return public, detail


def public_dose_adjustment_report(dose_adjustment_report: dict | None) -> dict:
    """Clinician-facing renal dose report with truncated label excerpts."""
    if not dose_adjustment_report:
        return dose_adjustment_report or {}

    report = dict(dose_adjustment_report)
    renal = dict(report.get("renal") or {})
    adjustments = []
    for adjustment in renal.get("adjustments") or []:
        pub = dict(adjustment)
        reference_url = pub.get("reference_url")
        for key in ("label_excerpt", "fda_dailymed_excerpt"):
            full = pub.pop(key, None)
            if full and not pub.get("excerpt_display"):
                pub["excerpt_display"] = truncate_excerpt(full)
        if reference_url:
            pub["reference_url"] = reference_url
        adjustments.append(pub)
    renal["adjustments"] = adjustments
    report["renal"] = renal

    hepatic_summary = hepatic_dose_summary(report)
    public_adjustments = []
    for adjustment in hepatic_summary.get("adjustments") or []:
        pub = dict(adjustment)
        for key in ("label_excerpt", "fda_dailymed_excerpt"):
            full = pub.pop(key, None)
            if full and not pub.get("excerpt_display"):
                pub["excerpt_display"] = truncate_excerpt(full)
        recommendation = pub.get("how_to_adjust") or pub.get("recommendation")
        if recommendation and not pub.get("recommendation_excerpt"):
            pub["recommendation_excerpt"] = truncate_excerpt(recommendation)
        public_adjustments.append(pub)
    report["hepatic"] = {
        "hepatic_dose_count": hepatic_summary.get("hepatic_dose_count", 0),
        "overall_severity": hepatic_summary.get("overall_severity", "none"),
        "child_pugh": hepatic_summary.get("child_pugh"),
        "hepatic_severity": hepatic_summary.get("hepatic_severity"),
        "lab_summary": hepatic_summary.get("lab_summary"),
        "adjustments": public_adjustments,
        "note": hepatic_summary.get("note"),
    }
    return report


def public_lactation_report(lactation_report: dict | None) -> dict:
    """Clinician-facing lactation safety report with truncated recommendation excerpts."""
    from backend.services.reports.reproductive_safety import (
        _public_finding_entry,
        lactation_safety_count,
    )

    if not lactation_report:
        return {
            "lactation_safety_count": 0,
            "lactation_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "patient_triggers_evaluated": [],
        }

    findings = [_public_finding_entry(item) for item in lactation_report.get("findings") or []]
    count = lactation_safety_count(lactation_report)
    return {
        "lactation_safety_count": count,
        "lactation_finding_count": count,
        "overall_severity": lactation_report.get("overall_severity", "none"),
        "findings": findings,
        "patient_triggers_evaluated": lactation_report.get("patient_triggers_evaluated") or [],
    }


def public_pregnancy_report(pregnancy_report: dict | None) -> dict:
    """Clinician-facing pregnancy safety report with truncated recommendation excerpts."""
    from backend.services.reports.reproductive_safety import (
        _public_finding_entry,
        pregnancy_safety_count,
    )

    if not pregnancy_report:
        return {
            "pregnancy_safety_count": 0,
            "pregnancy_dose_finding_count": 0,
            "overall_severity": "none",
            "findings": [],
            "patient_triggers_evaluated": [],
        }

    findings = [_public_finding_entry(item) for item in pregnancy_report.get("findings") or []]
    count = pregnancy_safety_count(pregnancy_report)
    return {
        "pregnancy_safety_count": count,
        "pregnancy_dose_finding_count": count,
        "overall_severity": pregnancy_report.get("overall_severity", "none"),
        "findings": findings,
        "patient_triggers_evaluated": pregnancy_report.get("patient_triggers_evaluated") or [],
        "pregnancy_trimester": pregnancy_report.get("pregnancy_trimester"),
    }


def _public_guideline_recommendations(recommendations_report: dict | None) -> dict:
    report = recommendations_report or {}
    public_items = []
    for item in report.get("recommendations") or []:
        public_items.append({
            "recommendation_id": item.get("recommendation_id"),
            "route_id": item.get("route_id"),
            "topic": item.get("topic"),
            "condition": item.get("condition"),
            "guideline": item.get("guideline"),
            "recommendation": item.get("recommendation"),
            "patient_context": item.get("patient_context"),
            "evidence": item.get("evidence"),
            "status": item.get("status"),
        })
    return {
        "recommendation_count": report.get("recommendation_count", len(public_items)),
        "recommendations": public_items,
    }


def _is_retrieval_error(item: dict) -> bool:
    if item.get("error"):
        return True
    message = str(item.get("message") or item.get("status_message") or "")
    return "403" in message or "forbidden" in message.lower()


def _guideline_public_status(guideline_report: dict) -> tuple[str, str]:
    rag_mode = guideline_report.get("rag_routing_mode")
    evidence = [
        item for item in (guideline_report.get("guideline_evidence") or [])
        if not _is_retrieval_error(item)
    ]
    routes = guideline_report.get("guideline_routes") or []
    rec_count = (guideline_report.get("guideline_recommendations") or {}).get("recommendation_count", 0)
    optimizer_findings = [
        item for item in (guideline_report.get("findings") or [])
        if item.get("rule_type") != "deprescribing"
    ]

    if optimizer_findings:
        return (
            "enabled",
            "Curated guideline optimizer rules identified therapy gaps for this regimen.",
        )
    if rag_mode in {"retrieval_unavailable", "error"}:
        return (
            "partial",
            "Live guideline retrieval was unavailable; curated optimizer findings may still apply.",
        )
    if rag_mode and (evidence or routes or rec_count):
        if routes and not evidence and all(route.get("status") == "source_not_indexed" for route in routes):
            return (
                "partial",
                "Condition routes matched but guideline sources are not indexed yet. "
                "Rebuild the guideline index to attach retrieved evidence.",
            )
        return (
            "enabled",
            "Condition-routed guideline retrieval is active for documented conditions.",
        )
    return (
        "not_enabled",
        "No condition-routed guideline retrieval or optimizer findings for this patient.",
    )


def public_guideline_report(guideline_report: dict) -> dict:
    evidence = []
    for item in guideline_report.get("guideline_evidence") or []:
        if _is_retrieval_error(item):
            continue
        text = item.get("text") or ""
        evidence.append({
            "route_id": item.get("route_id"),
            "matched_condition": item.get("matched_condition"),
            "society": item.get("society"),
            "guideline_title": item.get("guideline_title"),
            "document_title": item.get("document_title"),
            "category": item.get("category"),
            "source_url": item.get("source_url"),
            "similarity": item.get("similarity"),
            "recommendation_hint": item.get("recommendation_hint"),
            "excerpt_display": item.get("excerpt_display") or truncate_excerpt(text),
        })

    routes = []
    for route in guideline_report.get("guideline_routes") or []:
        route_evidence = []
        for item in route.get("evidence") or []:
            text = item.get("text") or ""
            route_evidence.append({
                "source_url": item.get("source_url"),
                "document_title": item.get("document_title"),
                "similarity": item.get("similarity"),
                "recommendation_hint": item.get("recommendation_hint"),
                "excerpt_display": item.get("excerpt_display") or truncate_excerpt(text),
            })
        routes.append({
            "route_id": route.get("route_id"),
            "matched_condition": route.get("matched_condition"),
            "display_name": route.get("display_name"),
            "society": route.get("society"),
            "guideline_title": route.get("guideline_title"),
            "query": route.get("query"),
            "status": route.get("status"),
            "evidence_count": route.get("evidence_count", 0),
            "evidence": route_evidence,
        })

    status, message = _guideline_public_status(guideline_report)

    return {
        "status": status,
        "message": message,
        "guideline_finding_count": guideline_report.get("guideline_finding_count", 0),
        "overall_severity": guideline_report.get("overall_severity", "none"),
        "findings": [
            {
                "rule_id": item.get("rule_id"),
                "rule_type": item.get("rule_type"),
                "match_type": item.get("match_type"),
                "severity": item.get("severity"),
                "headline": item.get("headline"),
                "route_id": item.get("route_id"),
                "matched_condition": item.get("matched_condition"),
                "matched_medications": item.get("matched_medications") or [],
                "reason": item.get("reason"),
                "reason_excerpt": truncate_excerpt(item.get("reason") or "") or None,
                "recommendation": item.get("recommendation"),
                "recommendation_excerpt": truncate_excerpt(item.get("recommendation") or "") or None,
                "guideline": item.get("guideline"),
                "source": item.get("source"),
                "reference_url": item.get("reference_url"),
                "recommendation_ref": item.get("recommendation_ref"),
                "evidence": item.get("evidence"),
                "evidence_metadata": item.get("evidence_metadata"),
                "therapeutic_alternatives": item.get("therapeutic_alternatives") or [],
            }
            for item in (guideline_report.get("findings") or [])
            if item.get("rule_type") != "deprescribing"
        ],
        "assessment_gaps": guideline_report.get("assessment_gaps") or [],
        "guideline_evidence": evidence,
        "guideline_routes": routes,
        "rag_routing_mode": guideline_report.get("rag_routing_mode"),
        "guideline_recommendations": _public_guideline_recommendations(
            guideline_report.get("guideline_recommendations"),
        ),
        "risk_calculators": format_risk_calculator_panel(
            guideline_report.get("risk_calculators"),
        ),
        "guideline_optimization": {
            "status": (
                "enabled"
                if any(
                    item.get("rule_type") != "deprescribing"
                    for item in (guideline_report.get("findings") or [])
                )
                else "no_findings"
            ),
            "message": (
                "Curated guideline optimizer rules evaluate medication-list gaps against "
                "condition-routed recommendations."
            ),
            "finding_count": len([
                item for item in (guideline_report.get("findings") or [])
                if item.get("rule_type") != "deprescribing"
            ]),
            "planned_sources": [
                "ADA",
                "ACC/AHA",
                "KDIGO",
                "GOLD",
                "GINA",
                "IDSA",
                "AHA heart failure",
                "Atrial fibrillation",
            ],
        },
        "conditions_evaluated": guideline_report.get("conditions_evaluated", 0),
    }


def strip_developer_fields(payload: dict) -> dict:
    """Remove internal scaffolding fields from clinician-facing pipeline output."""
    cleaned = dict(payload)

    optimization = dict(cleaned.get("optimization_report") or {})
    for key in ("planned_weights", "weight_model_note", "cost_note"):
        optimization.pop(key, None)
    if optimization:
        cleaned["optimization_report"] = optimization

    executive = dict(cleaned.get("executive_summary") or {})
    executive.pop("coverage_note", None)
    guideline_opt = dict(executive.get("guideline_optimization") or {})
    guideline_opt.pop("planned_capabilities", None)
    if guideline_opt:
        executive["guideline_optimization"] = guideline_opt
    if executive:
        cleaned["executive_summary"] = executive

    for report_key in (
        "medication_safety_report",
        "safety_issue_report",
        "lactation_report",
        "pregnancy_report",
        "pregnancy_dose_report",
        "deprescribing_report",
        "geriatric_safety_report",
        "substance_related_risk_report",
        "guideline_report",
        "allergy_report",
        "contraindication_report",
        "interaction_report",
        "dose_adjustment_report",
    ):
        report = cleaned.get(report_key)
        if isinstance(report, dict):
            report_copy = dict(report)
            report_copy.pop("coverage_note", None)
            cleaned[report_key] = report_copy

    return cleaned
