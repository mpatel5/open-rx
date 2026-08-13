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
from backend.services.knowledge.sources.screening.clinician_actions import (
    DECLINED_CLINICIAN_LABEL,
    DIAGNOSIS_NOT_ASSESSED,
    build_further_assessment_actions,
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

DEFAULT_SEX_PRE_SCREEN = {
    "title": "One detail before you begin",
    "explanation": (
        "This answer is needed only to select the appropriate alcohol screening question."
    ),
    "male_label": "Male",
    "female_label": "Female",
    "prefer_not_label": "Prefer not to say",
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


def _governance_ready_for_offer(instrument: dict[str, Any]) -> bool:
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
    return (
        active
        and license_status in {"approved", "verified"}
        and clinical_validation_status == "approved"
        and content_status == "available"
        and implementation_status == "full"
    )


def _has_substance_safety_context(findings: list[dict[str, Any]]) -> bool:
    """Medication/substance safety findings are offer context only — never TAPS scores."""
    return any(bool(finding) for finding in findings)


_OFFER_CONTEXT_CATEGORIES = frozenset(
    {
        "interaction",
        "geriatric_safety",
        "substance_related_risk",
        "substance_medication_safety",
        "substance_combination_safety",
    }
)


def medication_safety_offer_context_from_review(
    *,
    ranked_findings: list[Any] | None = None,
    interaction_report: dict[str, Any] | None = None,
    geriatric_safety_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Collect medication-safety findings that may unlock optional TAPS offer.

    These entries are offer context only. They must never be treated as TAPS
    responses, scores, diagnoses, or substance-use labels.
    """
    context: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(finding_id: str, category: str) -> None:
        key = f"{category}:{finding_id}"
        if not finding_id or key in seen:
            return
        seen.add(key)
        context.append(
            {
                "finding_id": finding_id,
                "category": category,
                "offer_context_only": True,
            }
        )

    for finding in ranked_findings or []:
        if isinstance(finding, dict):
            category = str(finding.get("category") or "")
            finding_id = str(
                finding.get("finding_id")
                or finding.get("id")
                or finding.get("headline")
                or category
            )
        else:
            category = str(getattr(finding, "category", "") or "")
            finding_id = str(
                getattr(finding, "finding_id", None)
                or (
                    finding.resolved_finding_id()
                    if hasattr(finding, "resolved_finding_id")
                    else None
                )
                or getattr(finding, "headline", None)
                or category
            )
        if category in _OFFER_CONTEXT_CATEGORIES:
            _add(finding_id, category)

    for entry in (interaction_report or {}).get("interactions") or []:
        _add(
            str(entry.get("finding_id") or entry.get("pair_label") or "interaction"),
            "interaction",
        )

    geriatric_findings = (geriatric_safety_report or {}).get("findings") or []
    for entry in geriatric_findings:
        if not isinstance(entry, dict):
            continue
        _add(
            str(entry.get("finding_id") or entry.get("headline") or "geriatric_safety"),
            str(entry.get("category") or "geriatric_safety"),
        )

    return context


def _clinician_offered_instrument(
    instrument_id: str,
    patient_facts: dict[str, Any] | None,
) -> bool:
    facts = patient_facts or {}
    offered = set(facts.get("clinician_offered_screening_instruments") or [])
    reoffer = set(facts.get("clinician_reoffer_screening_instruments") or [])
    if str(instrument_id) in offered or str(instrument_id) in reoffer:
        return True
    # Also honor persisted ScreeningSessionStore offers for this context.
    from backend.services.knowledge.sources.screening.session_store import ScreeningSessionStore

    latest = ScreeningSessionStore().latest_offer_for_context(
        instrument_id=str(instrument_id),
        clinician_review_id=str(facts.get("clinician_review_id") or "") or None,
        guest_session_id=str(facts.get("guest_session_id") or "") or None,
        patient_id=str(facts.get("patient_id") or "") or None,
    )
    return latest is not None


def _declined_in_current_context(
    instrument_id: str,
    patient_facts: dict[str, Any] | None,
) -> bool:
    facts = patient_facts or {}
    if str(instrument_id) in set(facts.get("clinician_reoffer_screening_instruments") or []):
        return False
    clinician_review_id = facts.get("clinician_review_id")
    guest_session_id = facts.get("guest_session_id")
    patient_id = facts.get("patient_id")
    if not clinician_review_id and not guest_session_id and not patient_id:
        return False
    from backend.services.knowledge.sources.screening.session_store import ScreeningSessionStore

    store = ScreeningSessionStore()
    decline = store.find_active_decline(
        instrument_id=str(instrument_id),
        clinician_review_id=str(clinician_review_id) if clinician_review_id else None,
        guest_session_id=str(guest_session_id) if guest_session_id else None,
        patient_id=str(patient_id) if patient_id else None,
    )
    if decline is None:
        return False
    latest_offer = store.latest_offer_for_context(
        instrument_id=str(instrument_id),
        clinician_review_id=str(clinician_review_id) if clinician_review_id else None,
        guest_session_id=str(guest_session_id) if guest_session_id else None,
        patient_id=str(patient_id) if patient_id else None,
    )
    if latest_offer is not None:
        offer_ctx = latest_offer.get("offer_context") or {}
        if offer_ctx.get("offer_kind") == "reoffer":
            # Explicit clinician re-offer supersedes decline for offer eligibility only.
            # Decline history rows remain intact.
            return False
    return True


def screening_context_patient_facts(patient: dict[str, Any] | None) -> dict[str, Any]:
    """Extract durable screening context IDs from the patient/report payload."""
    patient = dict(patient or {})
    nested = dict(patient.get("screening_context") or {})
    return {
        "clinician_review_id": (
            nested.get("clinician_review_id")
            or patient.get("clinician_review_id")
            or None
        ),
        "guest_session_id": (
            nested.get("guest_session_id")
            or patient.get("guest_session_id")
            or None
        ),
        "patient_id": (
            nested.get("patient_id")
            or patient.get("patient_id")
            or patient.get("id")
            or None
        ),
        "clinician_offered_screening_instruments": list(
            nested.get("clinician_offered_screening_instruments")
            or patient.get("clinician_offered_screening_instruments")
            or []
        ),
        "clinician_reoffer_screening_instruments": list(
            nested.get("clinician_reoffer_screening_instruments")
            or patient.get("clinician_reoffer_screening_instruments")
            or []
        ),
    }


def _serialize_screening_option(
    instrument: dict[str, Any],
    *,
    findings: list[dict[str, Any]] | None = None,
    patient_facts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Hybrid offer: clinician independent OR substance/medication-safety context.

    Medication findings never generate a TAPS score or positive screen.
    """
    instrument_id = str(instrument.get("instrument_id") or instrument.get("id") or "")
    governance_ready = _governance_ready_for_offer(instrument)
    context_findings = list(findings or [])
    context_findings.extend(
        list((patient_facts or {}).get("medication_safety_offer_context") or [])
    )
    safety_context = _has_substance_safety_context(context_findings)
    clinician_offered = _clinician_offered_instrument(instrument_id, patient_facts)
    declined = _declined_in_current_context(instrument_id, patient_facts)
    hybrid_eligible = clinician_offered or safety_context
    offered = governance_ready and hybrid_eligible and not declined

    offer_reasons: list[str] = []
    if clinician_offered:
        offer_reasons.append("clinician_offered")
    if safety_context:
        offer_reasons.append("substance_medication_safety_context")
    if declined:
        offer_reasons.append("declined_current_context")

    presentation = dict(instrument.get("presentation") or {})
    patient_presentation = dict(presentation.get("patient") or {})
    clinician_presentation = dict(presentation.get("clinician") or {})
    tool_card = dict(patient_presentation.get("tool_card") or {})
    sex_pre_screen = dict(patient_presentation.get("sex_pre_screen") or DEFAULT_SEX_PRE_SCREEN)
    return {
        "instrument_id": instrument_id,
        "title": clinician_presentation.get("title") or instrument.get("title"),
        "patient_title": patient_presentation.get("title"),
        "active": bool(instrument.get("active")),
        "license_status": str(instrument.get("license_status") or "pending_review"),
        "clinical_validation_status": instrument.get("clinical_validation_status"),
        "implementation_status": str(
            instrument.get("implementation_status")
            or ("metadata_only" if not instrument.get("questions") else "full")
        ),
        "content_status": str(
            instrument.get("content_status")
            or (
                "withheld"
                if str(instrument.get("implementation_status") or "") == "metadata_only"
                else "available"
            )
        ),
        "offered": offered,
        "optional_screening_available": offered,
        "availability": "available" if offered else "not_offered",
        "offer_policy": "hybrid",
        "offer_reasons": offer_reasons,
        "declined_current_context": declined,
        "medication_data_creates_taps_score": False,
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
            "attribution_label": patient_presentation.get("attribution_label")
            or tool_card.get("attribution_label"),
        },
        "sex_pre_screen": sex_pre_screen,
        "clinician_presentation": {
            "title": clinician_presentation.get("title"),
            "subtitle": clinician_presentation.get("subtitle"),
            "disclaimer": clinician_presentation.get("disclaimer"),
            "attribution_label": clinician_presentation.get("attribution_label"),
            "result_labels": clinician_presentation.get("result_labels") or {},
        },
        "source_provenance": instrument.get("source_provenance") or {},
    }


def _serialize_screening_result_for_clinician(result: dict[str, Any]) -> dict[str, Any]:
    status = str(result.get("status") or "completed")
    if status == "declined":
        return {
            "session_id": result.get("session_id"),
            "instrument_id": result.get("instrument_id"),
            "instrument_version": result.get("instrument_version"),
            "status": "declined",
            "completed_at": result.get("completed_at"),
            "clinician_status_label": DECLINED_CLINICIAN_LABEL,
            "source_defined_results": [],
            "dimension_results": [],
            "further_assessment_actions": [],
            "responses": {},
            "branching_history": [],
            "score_details": None,
            "interpretation": None,
            "score": None,
            "source_provenance": result.get("source_provenance") or {},
            "diagnosis": DIAGNOSIS_NOT_ASSESSED,
            "clinical_diagnosis": DIAGNOSIS_NOT_ASSESSED,
            "display_as_diagnosis": False,
            "adverse_flag": False,
            "result_type": "screening_declined",
            "requires_clinical_interpretation": False,
            "disclaimer": (
                result.get("clinician_disclaimer")
                or "Screening results are not a diagnosis and require clinical interpretation."
            ),
            "attribution_label": (
                result.get("attribution_label")
                or "Source: National Institute on Drug Abuse (NIDA) TAPS Tool"
            ),
        }

    score_result = result.get("score_result") or result.get("score_details") or {}
    interpretation = score_result.get("interpretation") or result.get("interpretation") or {}
    by_dimension = interpretation.get("by_dimension") or {}
    dimension_results = []
    for dimension_id, detail in by_dimension.items():
        dimension_results.append(
            {
                "dimension_id": dimension_id,
                "nida_category": detail.get("label"),
                "score": detail.get("score"),
                "status": detail.get("status") or "assessed",
                "band_id": detail.get("band_id"),
            }
        )
    source_defined = result.get("source_defined_results")
    if not source_defined:
        source_defined = [
            f"{entry['dimension_id']}: {entry['nida_category']}"
            for entry in dimension_results
            if entry.get("nida_category")
        ]
    if not source_defined and interpretation.get("label"):
        source_defined = [interpretation.get("label")]
    further_actions = build_further_assessment_actions(interpretation)
    clinician_presentation = result.get("clinician_presentation") or {}
    return {
        "session_id": result.get("session_id"),
        "instrument_id": result.get("instrument_id"),
        "instrument_version": result.get("instrument_version"),
        "status": status,
        "completed_at": result.get("completed_at"),
        "source_defined_results": source_defined or [],
        "dimension_results": dimension_results,
        "further_assessment_actions": further_actions,
        "responses": result.get("responses") or {},
        "branching_history": result.get("branching_history") or [],
        "score_details": score_result,
        "interpretation": interpretation,
        "source_provenance": result.get("source_provenance") or {},
        "diagnosis": DIAGNOSIS_NOT_ASSESSED,
        "clinical_diagnosis": DIAGNOSIS_NOT_ASSESSED,
        "display_as_diagnosis": False,
        "adverse_flag": False,
        "result_type": "screening_result",
        "requires_clinical_interpretation": True,
        "disclaimer": clinician_presentation.get("disclaimer")
        or result.get("clinician_disclaimer")
        or "Screening results are not a diagnosis and require clinical interpretation.",
        "attribution_label": clinician_presentation.get("attribution_label")
        or result.get("attribution_label")
        or "Source: National Institute on Drug Abuse (NIDA) TAPS Tool",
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
        presentation = dict(instrument_snapshot.get("presentation") or {})
        clinician_presentation = dict(presentation.get("clinician") or {})
        results.append(
            _serialize_screening_result_for_clinician(
                {
                    **session,
                    "score_result": score_result,
                    "clinician_presentation": clinician_presentation,
                    "clinician_disclaimer": clinician_presentation.get("disclaimer"),
                    "attribution_label": clinician_presentation.get("attribution_label"),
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
            screening_options.append(
                _serialize_screening_option(
                    instrument,
                    findings=clinician_findings,
                    patient_facts=patient_facts,
                )
            )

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
            "instrument_id": option.get("instrument_id"),
            "tool_kind": "screening_instrument",
            "title": (option.get("tool_card") or {}).get("title") or option.get("patient_title"),
            "description": (option.get("tool_card") or {}).get("description"),
            "offered": bool(option.get("offered")),
            "optional_screening_available": bool(option.get("optional_screening_available")),
            "declined_current_context": bool(option.get("declined_current_context")),
            "tool_card": option.get("tool_card") or {},
            "sex_pre_screen": option.get("sex_pre_screen") or DEFAULT_SEX_PRE_SCREEN,
            "patient_title": option.get("patient_title"),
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
