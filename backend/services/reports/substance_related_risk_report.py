"""Governed substance_related_risk report serialization — canonical findings only."""

from __future__ import annotations

import os
from typing import Any

from backend.models.finding import Evidence, Finding
from backend.services.knowledge.sources.patient_education.resource_provider import (
    collect_patient_education_concepts,
    patient_education_section_payload,
    resolve_patient_education_resources,
)
from backend.services.knowledge.snapshot import KnowledgeSnapshot, _load_snapshot
from backend.services.knowledge.sources.pathways.evaluator import PathwayEvaluator
from backend.services.knowledge.sources.pathways.registry import _pathway_from_dict
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.knowledge.substance_related_risk.opioid_trajectory.engine import (
    build_trajectory_from_patient_context,
)
from backend.services.knowledge.substance_related_risk.registry import (
    SubstanceRiskRegistry,
    staging_report_registry,
)
from backend.services.knowledge.substance_related_risk.screening_evaluator import (
    evaluate_screening_instruments,
)
from backend.services.reports.clinical_text import truncate_excerpt

FINDING_KIND_CLINICAL_SAFETY = "combination_safety"
FINDING_KIND_RESEARCH_SIGNAL = "research_only_safety_signal"
FINDING_KIND_SCREENING = "validated_screening_result"
FINDING_KIND_DIAGNOSIS = "clinical_diagnosis"

DEFAULT_DISPLAY_CONFIG = {
    "clinician_section_title": "Substance-related medication risk",
    "patient_section_title": "Medicine and substance safety",
    "collapsible_default_expanded": False,
}


def _parallel_staging_report_enabled() -> bool:
    return os.environ.get("OPENRX_SUBSTANCE_PARALLEL_STAGING", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _staging_snapshot_id() -> str | None:
    explicit = os.environ.get("OPENRX_SUBSTANCE_STAGING_SNAPSHOT", "").strip()
    if explicit:
        return explicit
    return os.environ.get("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", "").strip() or None


def _display_config_from_snapshot(snapshot: KnowledgeSnapshot | None) -> dict[str, Any]:
    if snapshot is None:
        return dict(DEFAULT_DISPLAY_CONFIG)
    manifest = snapshot.manifest or {}
    configured = dict(manifest.get("display_config") or {})
    merged = dict(DEFAULT_DISPLAY_CONFIG)
    merged.update(configured)
    return merged


def _evidence_payload(evidence_items: list[Evidence | dict[str, Any]]) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for item in evidence_items:
        if isinstance(item, Evidence):
            payloads.append(
                {
                    "source": item.source,
                    "source_type": item.source_type,
                    "reference_url": item.reference_url,
                    "excerpt": truncate_excerpt(item.evidence_excerpt) if item.evidence_excerpt else None,
                    "source_section": item.section,
                    "document_title": item.document_title,
                }
            )
            continue
        if isinstance(item, dict):
            payloads.append(
                {
                    "evidence_id": item.get("evidence_id") or item.get("id"),
                    "source_id": item.get("source_id"),
                    "source_type": item.get("sourceType") or item.get("source_type"),
                    "source_title": item.get("sourceTitle") or item.get("source_title"),
                    "reference_url": item.get("canonicalUrl") or item.get("canonical_url"),
                    "excerpt": truncate_excerpt(
                        item.get("exact_source_passage") or item.get("excerpt") or ""
                    )
                    or None,
                    "source_version": item.get("source_version") or item.get("sourceVersion"),
                    "content_hash": item.get("content_hash") or item.get("contentHash"),
                    "section_name": item.get("section_name") or item.get("sourceSection"),
                }
            )
    return payloads


def _serialize_clinician_finding(finding_entry: dict[str, Any]) -> dict[str, Any] | None:
    extra = dict(finding_entry.get("extra") or {})
    finding_kind = str(extra.get("finding_kind") or FINDING_KIND_CLINICAL_SAFETY)
    if finding_kind in {FINDING_KIND_RESEARCH_SIGNAL, FINDING_KIND_DIAGNOSIS}:
        return None
    if finding_kind not in {
        FINDING_KIND_CLINICAL_SAFETY,
        "substance_medication_safety",
        "substance_combination_safety",
    }:
        if finding_kind.endswith("_diagnosis"):
            return None

    clinician = dict(extra.get("clinician_presentation") or {})
    recommendations = list(extra.get("source_recommendations") or [])
    recommendation_payloads = [
        {
            "recommendation_id": rec.get("recommendation_id") or rec.get("id"),
            "action": rec.get("action") or rec.get("display"),
            "audience": rec.get("audience"),
            "evidence_refs": list(rec.get("evidence_refs") or []),
            "presentation": rec.get("presentation") or {},
        }
        for rec in recommendations
    ]
    evidence = _evidence_payload(list(finding_entry.get("evidence") or []))

    return {
        "finding_kind": "clinical_safety_finding",
        "finding_id": finding_entry.get("finding_id"),
        "title": clinician.get("title") or finding_entry.get("headline"),
        "priority": finding_entry.get("severity"),
        "matched_exposures": list(extra.get("matched_exposures") or []),
        "supported_outcomes": list(extra.get("supported_outcomes") or []),
        "recommendations": recommendation_payloads,
        "screening_status": extra.get("screening_status"),
        "intervention_pathway": extra.get("intervention_pathway"),
        "evidence": evidence,
        "source_provenance": {
            "source_document_id": extra.get("source_document_id"),
            "source_version": extra.get("source_version"),
            "source_section": extra.get("source_section"),
            "source_passage": extra.get("source_passage"),
        },
        "snapshot_id": extra.get("knowledge_snapshot_id"),
        "criterion_version": extra.get("criterion_version"),
        "category": finding_entry.get("category"),
    }


def _serialize_patient_finding(finding_entry: dict[str, Any]) -> dict[str, Any] | None:
    extra = dict(finding_entry.get("extra") or {})
    finding_kind = str(extra.get("finding_kind") or FINDING_KIND_CLINICAL_SAFETY)
    if finding_kind in {FINDING_KIND_RESEARCH_SIGNAL, FINDING_KIND_DIAGNOSIS}:
        return None

    patient = dict(extra.get("patient_presentation") or {})
    recommendations = list(extra.get("source_recommendations") or [])
    patient_actions = []
    for rec in recommendations:
        presentation = rec.get("presentation") or {}
        patient_variant = presentation.get("patient") or {}
        summary = patient_variant.get("summary") or rec.get("patient_summary")
        if summary:
            patient_actions.append(summary)

    return {
        "finding_kind": "clinical_safety_finding",
        "what_openrx_detected": patient.get("title") or finding_entry.get("headline"),
        "why_it_may_matter": patient.get("summary") or finding_entry.get("rationale"),
        "source_supported_next_step": patient_actions[0] if patient_actions else patient.get("next_step"),
        "optional_screening_available": bool(extra.get("optional_screening_available")),
        "clinician_review_required": bool(extra.get("clinician_review_required", True)),
        "snapshot_id": extra.get("knowledge_snapshot_id"),
        "criterion_version": extra.get("criterion_version"),
    }


def _serialize_research_signal(signal: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_id": signal.get("signal_id") or signal.get("id"),
        "finding_kind": FINDING_KIND_RESEARCH_SIGNAL,
        "status": signal.get("status"),
        "eligible_for_runtime_detection": signal.get("eligible_for_runtime_detection"),
        "report_count": signal.get("report_count"),
        "limitations": list(signal.get("limitations") or []),
        "query_definition": signal.get("query_definition") or {},
        "emits_patient_finding": False,
    }


def _serialize_screening_option(instrument: dict[str, Any]) -> dict[str, Any]:
    active = bool(instrument.get("active"))
    license_status = str(instrument.get("license_status") or "pending_review")
    implementation_status = str(
        instrument.get("implementation_status")
        or ("metadata_only" if not instrument.get("questions") else "full")
    )
    content_status = str(
        instrument.get("content_status")
        or ("withheld" if implementation_status == "metadata_only" else "available")
    )
    clinical_validation_status = instrument.get("clinical_validation_status")
    presentation = dict(instrument.get("presentation") or {})
    offered = (
        active
        and license_status in {"approved", "verified"}
        and clinical_validation_status == "approved"
        and content_status == "available"
        and implementation_status == "full"
    )
    patient_presentation = dict(presentation.get("patient") or {})
    tool_card = dict(patient_presentation.get("tool_card") or {})
    return {
        "instrument_id": instrument.get("instrument_id") or instrument.get("id"),
        "title": presentation.get("clinician", {}).get("title") or instrument.get("title"),
        "patient_title": patient_presentation.get("title"),
        "active": active,
        "license_status": license_status,
        "clinical_validation_status": clinical_validation_status,
        "implementation_status": implementation_status,
        "content_status": content_status,
        "offered": offered,
        "optional_screening_available": offered,
        "availability": "available" if offered else "not_offered",
        "tool_card": {
            "title": tool_card.get("title"),
            "description": tool_card.get("description"),
            "disclaimer": tool_card.get("disclaimer"),
            "start_label": tool_card.get("start_label"),
            "decline_label": tool_card.get("decline_label"),
            "official_source_label": tool_card.get("official_source_label"),
            "official_source_url": tool_card.get("official_source_url")
            or instrument.get("official_source_url")
            or (instrument.get("governance") or {}).get("official_source_url"),
        },
        "source_provenance": instrument.get("source_provenance") or {},
    }


def _serialize_screening_result_for_clinician(result: dict[str, Any]) -> dict[str, Any]:
    score_result = result.get("score_result") or result.get("score_details") or {}
    interpretation = score_result.get("interpretation") or result.get("interpretation") or {}
    source_defined = result.get("source_defined_results")
    if not source_defined and interpretation.get("label"):
        source_defined = [interpretation.get("label")]
    return {
        "session_id": result.get("session_id"),
        "instrument_id": result.get("instrument_id"),
        "instrument_version": result.get("instrument_version"),
        "status": result.get("status") or "completed",
        "completed_at": result.get("completed_at"),
        "source_defined_results": source_defined or [],
        "responses": result.get("responses") or {},
        "branching_history": result.get("branching_history") or [],
        "score_details": score_result,
        "interpretation": interpretation,
        "source_provenance": result.get("source_provenance") or {},
        "clinical_diagnosis": "Not determined",
        "display_as_diagnosis": False,
        "result_type": "screening_result",
        "requires_clinical_interpretation": True,
    }


def _screening_results_for_clinician_review(clinician_review_id: str | None) -> list[dict[str, Any]]:
    if not clinician_review_id:
        return []
    from backend.services.knowledge.sources.screening.session_store import ScreeningSessionStore

    store = ScreeningSessionStore()
    sessions = store.list_for_clinician_review(str(clinician_review_id), include_responses=True)
    results: list[dict[str, Any]] = []
    for session in sessions:
        score_result = session.get("score_result") or {}
        instrument_snapshot = session.get("instrument_snapshot") or {}
        results.append(
            _serialize_screening_result_for_clinician(
                {
                    **session,
                    "score_result": score_result,
                    "source_provenance": {
                        "official_source_url": instrument_snapshot.get("official_source_url"),
                        "source_refs": instrument_snapshot.get("source_refs") or [],
                        "snapshot_id": session.get("snapshot_id"),
                    },
                }
            )
        )
    return results


def _serialize_pathway(pathway: dict[str, Any]) -> dict[str, Any]:
    active = bool(pathway.get("active"))
    license_status = str(pathway.get("license_status") or pathway.get("review_status") or "pending_review")
    return {
        "pathway_id": pathway.get("pathway_id") or pathway.get("id"),
        "active": active,
        "license_status": license_status,
        "executable": active and license_status == "approved",
        "source_provenance": pathway.get("source_provenance") or {},
        "source_refs": list(pathway.get("source_refs") or []),
    }


def _serialize_screening_result(result: dict[str, Any], instrument: dict[str, Any]) -> dict[str, Any]:
    interpretation = dict(result.get("interpretation") or {})
    return {
        "instrument_id": result.get("instrument_id"),
        "finding_kind": "screening_result",
        "result_kind": result.get("result_kind"),
        "emits_diagnosis": bool(result.get("emits_diagnosis")),
        "interpretation_label": interpretation.get("label"),
        "score": result.get("score"),
        "license_status": result.get("license_status"),
        "offered": bool(instrument.get("active")) and str(instrument.get("license_status")) == "approved",
        "display_as_diagnosis": False,
    }


def _finding_entry_from_model(finding: Finding) -> dict[str, Any]:
    return {
        "finding_id": finding.finding_id,
        "severity": finding.severity,
        "category": finding.category,
        "headline": finding.headline_value(),
        "rationale": finding.rationale,
        "recommendation": finding.recommendation,
        "medications": finding.medications,
        "extra": finding.extra,
        "evidence": finding.evidence,
    }


def _aggregate_source_provenance(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    provenance: list[dict[str, Any]] = []
    for finding in findings:
        block = finding.get("source_provenance") or {}
        key = (
            str(block.get("source_document_id") or ""),
            str(block.get("source_version") or ""),
            str(block.get("source_section") or ""),
        )
        if key in seen or not any(key):
            continue
        seen.add(key)
        provenance.append(block)
    return provenance


def build_governed_substance_related_risk_report(
    ci_report: dict[str, Any] | None,
    *,
    snapshot: KnowledgeSnapshot | None = None,
    screening_responses: dict[str, Any] | None = None,
    pathway_context: dict[str, Any] | None = None,
    patient_facts: dict[str, Any] | None = None,
    include_parallel_staging: bool | None = None,
) -> dict[str, Any]:
    """Transform CI findings and governed snapshot records into clinician/patient report views."""
    report = dict(ci_report or {})
    findings = list(report.get("findings") or [])
    snapshot = snapshot or (_load_snapshot(_staging_snapshot_id()) if _staging_snapshot_id() else None)
    display_config = _display_config_from_snapshot(snapshot)

    clinician_findings = []
    patient_findings = []
    for entry in findings:
        serialized_clinician = _serialize_clinician_finding(entry)
        if serialized_clinician:
            clinician_findings.append(serialized_clinician)
        serialized_patient = _serialize_patient_finding(entry)
        if serialized_patient:
            patient_findings.append(serialized_patient)

    research_signals = []
    screening_options = []
    intervention_pathways = []
    screening_results = []
    aggregated_evidence: list[dict[str, Any]] = []

    if snapshot is not None:
        for signal in getattr(snapshot, "safety_signals", ()) or ():
            research_signals.append(_serialize_research_signal(signal))

        registry = SubstanceRiskRegistry.from_snapshot(snapshot)
        instrument_by_id = {
            str(item.get("instrument_id") or item.get("id") or ""): item
            for item in snapshot.screening_instruments
        }
        for instrument in snapshot.screening_instruments:
            screening_options.append(_serialize_screening_option(instrument))

        for pathway_record in getattr(snapshot, "intervention_pathways", ()) or ():
            intervention_pathways.append(_serialize_pathway(pathway_record))

        if registry is not None and screening_responses is not None:
            for result in evaluate_screening_instruments(
                responses=screening_responses,
                registry=registry,
                patient_facts=patient_facts,
            ):
                instrument = instrument_by_id.get(str(result.get("instrument_id") or ""), {})
                screening_results.append(_serialize_screening_result(result, instrument))

        clinician_review_id = (patient_facts or {}).get("clinician_review_id")
        for session_result in _screening_results_for_clinician_review(
            str(clinician_review_id) if clinician_review_id else None
        ):
            if not any(
                existing.get("session_id") == session_result.get("session_id")
                for existing in screening_results
            ):
                screening_results.append(session_result)

        if pathway_context is not None:
            evaluator = PathwayEvaluator()
            for index, pathway_record in enumerate(getattr(snapshot, "intervention_pathways", ()) or ()):
                pathway_status = intervention_pathways[index]
                if not pathway_status.get("executable"):
                    pathway_status["evaluation"] = {
                        "eligible": False,
                        "reason": "inactive_or_pending_license",
                    }
                    continue
                pathway = _pathway_from_dict(pathway_record)
                pathway_status["evaluation"] = evaluator.evaluate(
                    pathway=pathway,
                    context=pathway_context,
                    patient_facts=patient_facts,
                )

        for evidence_record in snapshot.evidence:
            aggregated_evidence.extend(_evidence_payload([evidence_record]))

    for finding in clinician_findings:
        aggregated_evidence.extend(finding.get("evidence") or [])

    parallel_staging = None
    if include_parallel_staging if include_parallel_staging is not None else _parallel_staging_report_enabled():
        parallel_staging = build_parallel_staging_section(
            snapshot=snapshot,
            patient=(patient_facts or {}).get("patient"),
            medications=(patient_facts or {}).get("medications"),
            patient_facts=patient_facts,
        )

    education_concepts = collect_patient_education_concepts(findings, snapshot=snapshot)
    patient_education_resources = resolve_patient_education_resources(
        snapshot=snapshot,
        concepts=education_concepts,
        enrich=True,
    )
    patient_education = patient_education_section_payload(patient_education_resources)

    status = str((report.get("metadata") or {}).get("status") or "no_findings")
    summary = {
        "finding_count": len(clinician_findings),
        "overall_severity": report.get("overall_severity", "none"),
        "clinical_safety_finding_count": len(clinician_findings),
        "research_signal_count": len(research_signals),
        "screening_option_count": len(screening_options),
        "intervention_pathway_count": len(intervention_pathways),
    }

    # OST (OpenRx safety trajectory) extends this report; it does not create a new CI family.
    patient_for_trajectory = dict((patient_facts or {}).get("patient") or {})
    if (patient_facts or {}).get("medications") and "medications" not in patient_for_trajectory:
        patient_for_trajectory["medications"] = (patient_facts or {}).get("medications")
    opioid_safety_trajectory = build_trajectory_from_patient_context(
        patient=patient_for_trajectory,
        substance_report={
            "findings": clinician_findings,
            "screening_results": screening_results,
            "snapshot_id": snapshot.snapshot_id if snapshot else None,
            "metadata": dict(report.get("metadata") or {}),
        },
        prior_assessments=list(patient_for_trajectory.get("opioid_trajectory_history") or []),
    )

    return {
        "status": status,
        "summary": summary,
        "display_config": display_config,
        "opioid_safety_trajectory": opioid_safety_trajectory,
        "findings": clinician_findings,
        "matched_exposures": [
            exposure
            for finding in clinician_findings
            for exposure in finding.get("matched_exposures") or []
        ],
        "supported_outcomes": [
            outcome
            for finding in clinician_findings
            for outcome in finding.get("supported_outcomes") or []
        ],
        "priority": report.get("overall_severity", "none"),
        "recommendations": [
            recommendation
            for finding in clinician_findings
            for recommendation in finding.get("recommendations") or []
        ],
        "screening_options": screening_options,
        "screening_results": screening_results,
        "intervention_pathways": intervention_pathways,
        "research_only_safety_signals": research_signals,
        "evidence": aggregated_evidence,
        "patient_education": patient_education,
        "patient_education_resources": patient_education_resources,
        "source_provenance": _aggregate_source_provenance(clinician_findings),
        "snapshot_id": snapshot.snapshot_id if snapshot else None,
        "criterion_version": clinician_findings[0].get("criterion_version") if clinician_findings else None,
        "clinician": {
            "section_title": display_config.get("clinician_section_title"),
            "collapsible_default_expanded": display_config.get("collapsible_default_expanded", False),
            "findings": clinician_findings,
        },
        "patient": {
            "section_title": display_config.get("patient_section_title"),
            "items": patient_findings,
            "patient_education": patient_education,
            "patient_education_resources": patient_education_resources,
        },
        "metadata": dict(report.get("metadata") or {}),
        "parallel_staging": parallel_staging,
    }


def build_parallel_staging_section(
    *,
    snapshot: KnowledgeSnapshot | None = None,
    patient: dict[str, Any] | None = None,
    medications: list[dict[str, Any]] | None = None,
    patient_facts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate candidate criteria for parallel staging reports without runtime emission."""
    snapshot_id = _staging_snapshot_id()
    snapshot = snapshot or (_load_snapshot(snapshot_id) if snapshot_id else None)
    if snapshot is None:
        return {"enabled": False, "reason": "no_staging_snapshot"}

    staging_registry = staging_report_registry(snapshot)
    if staging_registry is None or not staging_registry.criteria:
        return {
            "enabled": True,
            "snapshot_id": snapshot.snapshot_id,
            "candidate_findings": [],
            "runtime_emitted": False,
        }

    findings = evaluate_substance_related_risk_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=(patient_facts or {}).get("risk_calculators"),
        registry=staging_registry,
    )
    candidate_entries = [
        entry
        for entry in (
            _serialize_clinician_finding(_finding_entry_from_model(finding))
            for finding in findings
        )
        if entry
    ]

    return {
        "enabled": True,
        "snapshot_id": snapshot.snapshot_id,
        "runtime_emitted": False,
        "candidate_findings": candidate_entries,
        "candidate_finding_count": len(candidate_entries),
    }


def public_substance_related_risk_report(report: dict[str, Any] | None) -> dict[str, Any]:
    """Public clinician-facing projection of the governed substance risk report."""
    report = dict(report or {})
    findings = report.get("findings") or []
    return {
        "status": report.get("status", "no_findings"),
        "summary": report.get("summary") or {},
        "display_config": report.get("display_config") or {},
        "finding_count": (report.get("summary") or {}).get("finding_count", len(findings)),
        "overall_severity": (report.get("summary") or {}).get("overall_severity", "none"),
        "findings": findings,
        "opioid_safety_trajectory": report.get("opioid_safety_trajectory"),
        "screening_options": report.get("screening_options") or [],
        "screening_results": report.get("screening_results") or [],
        "intervention_pathways": report.get("intervention_pathways") or [],
        "research_only_safety_signals": report.get("research_only_safety_signals") or [],
        "evidence": report.get("evidence") or [],
        "source_provenance": report.get("source_provenance") or [],
        "snapshot_id": report.get("snapshot_id"),
        "criterion_version": report.get("criterion_version"),
        "clinician": report.get("clinician") or {},
        "patient": report.get("patient") or {},
        "parallel_staging": report.get("parallel_staging"),
        "metadata": report.get("metadata") or {},
    }


def substance_related_risk_finding_count(report: dict[str, Any] | None) -> int:
    if not report:
        return 0
    summary = report.get("summary") or {}
    return int(
        summary.get("clinical_safety_finding_count")
        or summary.get("finding_count")
        or len(report.get("findings") or [])
    )


def patient_substance_related_risk_section(report: dict[str, Any] | None) -> dict[str, Any] | None:
    governed = report or {}
    patient = governed.get("patient") or {}
    items = patient.get("items") or []
    screening_options = list(governed.get("screening_options") or [])
    screening_results = list(governed.get("screening_results") or [])
    patient_education = patient.get("patient_education") or governed.get("patient_education")
    patient_education_resources = list(
        patient.get("patient_education_resources")
        or governed.get("patient_education_resources")
        or []
    )
    opioid_safety_trajectory = governed.get("opioid_safety_trajectory")
    patient_ost = ((opioid_safety_trajectory or {}).get("assessment") or {}).get(
        "patient_presentation"
    ) or (opioid_safety_trajectory or {}).get("patient_presentation")
    show_ost = bool((patient_ost or {}).get("show"))
    if (
        not items
        and not screening_options
        and not screening_results
        and not patient_education_resources
        and not show_ost
    ):
        return None
    display = governed.get("display_config") or {}
    offered_tools = [option for option in screening_options if option.get("offered")]
    additional_tools = [
        {
            "tool_id": option.get("instrument_id"),
            "tool_kind": "screening_instrument",
            "title": (option.get("tool_card") or {}).get("title") or option.get("patient_title"),
            "description": (option.get("tool_card") or {}).get("description"),
            "offered": bool(option.get("offered")),
            "optional_screening_available": bool(option.get("optional_screening_available")),
            "tool_card": option.get("tool_card") or {},
        }
        for option in screening_options
    ]
    return {
        "section_title": patient.get("section_title") or display.get("patient_section_title"),
        "items": items,
        "screening_options": [
            option
            for option in screening_options
            if option.get("patient_title") or option.get("tool_card", {}).get("title")
        ],
        "additional_tools": additional_tools,
        "optional_screening_available": any(
            tool.get("optional_screening_available") for tool in additional_tools
        ),
        "screening_results": screening_results,
        "patient_education": patient_education,
        "patient_education_resources": patient_education_resources,
        "opioid_safety_trajectory": opioid_safety_trajectory if show_ost else None,
        "collapsible_default_expanded": display.get("collapsible_default_expanded", False),
    }
