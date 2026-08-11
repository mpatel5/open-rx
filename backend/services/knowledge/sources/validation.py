"""Cross-source validation for governed substance-related knowledge."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.snapshot import KnowledgeSnapshot
from backend.services.knowledge.substance_related_risk.registry import SUBSTANCE_RISK_FAMILY
from backend.services.knowledge.substance_related_risk.validation import (
    FORBIDDEN_SCREENING_DIAGNOSIS_FIELDS,
    validate_substance_risk_snapshot as _validate_core_snapshot,
)

FORBIDDEN_RUNTIME_ONLY_EVIDENCE = frozenset({"openfda_drug_event"})
QUALIFIER_HINTS = (
    "consider",
    "when appropriate",
    "use particular caution",
    "individualize",
    "weigh benefits and risks",
    "use clinical judgment",
)
MANDATORY_ACTION_MARKERS = (
    "must ",
    "required",
    "do not ",
    "never ",
    "always ",
)


def validate_evidence_record(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    evidence_id = str(record.get("evidence_id") or record.get("id") or "")
    if not evidence_id:
        errors.append("evidence_missing_id")
    if not str(record.get("source_id") or ""):
        errors.append(f"evidence_missing_source_id:{evidence_id}")
    if not str(record.get("source_version") or record.get("sourceVersion") or ""):
        errors.append(f"evidence_missing_source_version:{evidence_id}")
    passage = record.get("exact_source_passage") or record.get("excerpt")
    if not passage:
        errors.append(f"evidence_missing_exact_passage:{evidence_id}")
    if not str(record.get("content_hash") or record.get("contentHash") or ""):
        errors.append(f"evidence_missing_content_hash:{evidence_id}")
    if not str(record.get("canonicalUrl") or record.get("canonical_url") or record.get("official_source_url") or ""):
        errors.append(f"evidence_missing_official_url:{evidence_id}")
    return errors


def validate_recommendation_record(record: dict[str, Any], snapshot: KnowledgeSnapshot) -> list[str]:
    errors: list[str] = []
    recommendation_id = str(record.get("recommendation_id") or record.get("id") or "")
    if not recommendation_id:
        errors.append("recommendation_missing_id")
        return errors
    if not str(record.get("official_source_url") or record.get("canonical_url") or record.get("source_document_id") or ""):
        errors.append(f"recommendation_missing_official_url:{recommendation_id}")
    if not str(record.get("source_version") or ""):
        errors.append(f"recommendation_missing_source_version:{recommendation_id}")
    if not str(record.get("recommendation_identifier") or record.get("source_section") or ""):
        errors.append(f"recommendation_missing_identifier:{recommendation_id}")
    evidence_refs = list(record.get("evidence_refs") or [])
    if not evidence_refs:
        errors.append(f"recommendation_missing_evidence:{recommendation_id}")
    for evidence_id in evidence_refs:
        if not _evidence_exists(snapshot, evidence_id):
            errors.append(f"recommendation_unknown_evidence:{recommendation_id}:{evidence_id}")
    if record.get("active") and str(record.get("review_status") or "") != "approved":
        errors.append(f"recommendation_active_without_review:{recommendation_id}")
    action_text = " ".join(
        str(record.get(key) or "")
        for key in ("clinician_text", "patient_text", "action", "display")
    ).lower()
    qualifiers = list(record.get("qualifiers") or [])
    if qualifiers and any(marker in action_text for marker in MANDATORY_ACTION_MARKERS):
        errors.append(f"recommendation_qualified_source_mandatory_action:{recommendation_id}")
    return errors


def validate_safety_signal(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    signal_id = str(record.get("signal_id") or record.get("id") or "")
    if record.get("eligible_for_runtime_detection") is True:
        errors.append(f"safety_signal_runtime_eligible_forbidden:{signal_id}")
    if str(record.get("status") or "") != "research_only":
        errors.append(f"safety_signal_status_must_be_research_only:{signal_id}")
    return errors


def validate_source_artifact(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    source_id = str(record.get("source_id") or "")
    if not source_id:
        errors.append("source_artifact_missing_source_id")
    official_url = str(record.get("official_source_url") or "")
    if not official_url:
        errors.append(f"source_artifact_missing_official_source_url:{source_id}")
    elif not official_url.startswith("https://"):
        errors.append(f"source_artifact_requires_https:{source_id}")
    for field in (
        "publisher",
        "document_identifier",
        "document_version",
        "retrieved_at",
        "content_hash",
        "media_type",
        "local_artifact_path",
    ):
        if not str(record.get(field) or ""):
            errors.append(f"source_artifact_missing_{field}:{source_id}")
    return errors


def validate_screening_instrument_governance(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    instrument_id = str(record.get("instrument_id") or record.get("id") or "")
    governance = record.get("governance") or {}
    if not str(governance.get("official_source_url") or record.get("official_source_url") or ""):
        errors.append(f"screening_missing_official_url:{instrument_id}")
    if not str(governance.get("source_hash") or record.get("source_hash") or ""):
        errors.append(f"screening_missing_source_hash:{instrument_id}")
    if not str(record.get("version") or ""):
        errors.append(f"screening_missing_version:{instrument_id}")
    if record.get("active") and str(record.get("license_status") or "") not in {
        "approved",
        "verified",
        "public_domain_verified",
    }:
        errors.append(f"screening_missing_license_review:{instrument_id}")
    if record.get("active") and str(record.get("clinical_validation_status") or "") != "approved":
        errors.append(f"screening_active_without_clinical_validation:{instrument_id}")
    implementation_status = str(record.get("implementation_status") or governance.get("implementation_status") or "")
    content_status = str(record.get("content_status") or governance.get("content_status") or "")
    if implementation_status == "metadata_only" and content_status not in {"", "withheld"}:
        errors.append(f"screening_metadata_only_requires_withheld_content:{instrument_id}")
    if content_status == "withheld" and (record.get("questions") or record.get("scoring_rules")):
        errors.append(f"screening_withheld_content_must_not_store_questions:{instrument_id}")
    if record.get("active") and str(record.get("review_status") or "") != "approved":
        errors.append(f"screening_active_without_review:{instrument_id}")
    for forbidden in FORBIDDEN_SCREENING_DIAGNOSIS_FIELDS:
        if forbidden in record:
            errors.append(f"screening_diagnosis_field:{instrument_id}:{forbidden}")
    return errors


def validate_patient_education_resource(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    resource_id = str(record.get("resource_id") or "")
    if not resource_id:
        errors.append("patient_education_resource_missing_id")
        return errors
    if str(record.get("resource_type") or "") != "patient_education":
        errors.append(f"patient_education_resource_invalid_type:{resource_id}")
    topic_url = str(record.get("topic_url") or "")
    if not topic_url.startswith("https://"):
        errors.append(f"patient_education_resource_requires_https:{resource_id}")
    if not str(record.get("title") or ""):
        errors.append(f"patient_education_resource_missing_title:{resource_id}")
    if not (record.get("applicable_concepts") or []):
        errors.append(f"patient_education_resource_missing_concepts:{resource_id}")
    if not (record.get("learn_topics") or []):
        errors.append(f"patient_education_resource_missing_learn_topics:{resource_id}")
    if str(record.get("source_method") or "") not in {"medlineplus_api", ""}:
        errors.append(f"patient_education_resource_unknown_source_method:{resource_id}")
    return errors


def validate_pathway_governance(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    pathway_id = str(record.get("pathway_id") or record.get("id") or "")
    governance = record.get("governance") or {}
    if not (record.get("source_refs") or []):
        errors.append(f"pathway_missing_source_provenance:{pathway_id}")
    if not str(governance.get("official_source_url") or record.get("official_source_url") or ""):
        errors.append(f"pathway_missing_official_url:{pathway_id}")
    if not str(governance.get("source_hash") or record.get("source_hash") or ""):
        errors.append(f"pathway_missing_source_hash:{pathway_id}")
    if record.get("active") and str(record.get("license_status") or "") not in {
        "approved",
        "public_domain_verified",
    }:
        errors.append(f"pathway_missing_license_review:{pathway_id}")
    if record.get("active") and str(record.get("review_status") or "") != "approved":
        errors.append(f"pathway_active_without_review:{pathway_id}")
    return errors


def validate_corroboration_sources(snapshot: KnowledgeSnapshot) -> list[str]:
    errors: list[str] = []
    dailymed_links: dict[str, set[str]] = {}
    for record in snapshot.evidence:
        evidence_id = str(record.get("id") or record.get("evidence_id") or "")
        dailymed_id = str(record.get("related_dailymed_source_id") or "")
        if dailymed_id:
            dailymed_links.setdefault(dailymed_id, set()).add(evidence_id)

    for criterion in snapshot.criteria:
        if str(criterion.get("family") or "") != SUBSTANCE_RISK_FAMILY:
            continue
        criterion_id = str(criterion.get("criterion_id") or criterion.get("id") or "")
        corroborating = list(criterion.get("corroborating_source_ids") or [])
        if len(corroborating) < 2:
            continue
        linked_groups = {
            dailymed_id
            for source_id in corroborating
            for dailymed_id, evidence_ids in dailymed_links.items()
            if any(
                _evidence_source_id(snapshot, evidence_id) == source_id
                for evidence_id in evidence_ids
            )
        }
        openfda_only = all(source_id.startswith("openfda:") for source_id in corroborating)
        if openfda_only and len(linked_groups) == 1 and len(corroborating) > 1:
            errors.append(f"criterion_dailymed_openfda_duplicate_corroboration:{criterion_id}")
    return errors


def validate_substance_evidence_snapshot(snapshot: KnowledgeSnapshot) -> tuple[bool, list[str]]:
    ok, errors = _validate_core_snapshot(snapshot)
    pathway_ids = {
        str(record.get("pathway_id") or record.get("id") or "")
        for record in getattr(snapshot, "intervention_pathways", ())
    }
    instrument_ids = {
        str(record.get("instrument_id") or record.get("id") or "")
        for record in snapshot.screening_instruments
    }

    for record in snapshot.evidence:
        errors.extend(validate_evidence_record(record))

    for record in snapshot.recommendations:
        errors.extend(validate_recommendation_record(record, snapshot))

    for record in getattr(snapshot, "safety_signals", ()) or ():
        errors.extend(validate_safety_signal(record))

    for record in getattr(snapshot, "source_artifacts", ()) or ():
        errors.extend(validate_source_artifact(record))

    for criterion in snapshot.criteria:
        if str(criterion.get("family") or "") != SUBSTANCE_RISK_FAMILY:
            continue
        criterion_id = str(criterion.get("criterion_id") or criterion.get("id") or "")
        evidence_refs = list(criterion.get("evidence_refs") or criterion.get("evidenceIds") or [])
        if evidence_refs and all(
            _evidence_source_type(snapshot, evidence_id) in FORBIDDEN_RUNTIME_ONLY_EVIDENCE
            for evidence_id in evidence_refs
        ):
            errors.append(f"criterion_adverse_event_only_forbidden:{criterion_id}")

        for pathway_id in criterion.get("pathway_refs") or []:
            if pathway_id not in pathway_ids:
                errors.append(f"criterion_unknown_pathway:{criterion_id}:{pathway_id}")

        for instrument_id in criterion.get("screening_instrument_refs") or []:
            if instrument_id not in instrument_ids:
                errors.append(f"criterion_unknown_screening_instrument:{criterion_id}:{instrument_id}")

    for instrument in snapshot.screening_instruments:
        errors.extend(validate_screening_instrument_governance(instrument))

    for pathway in getattr(snapshot, "intervention_pathways", ()) or ():
        errors.extend(validate_pathway_governance(pathway))

    for resource in getattr(snapshot, "patient_education_resources", ()) or ():
        errors.extend(validate_patient_education_resource(resource))

    for review in getattr(snapshot, "knowledge_reviews", ()) or ():
        from backend.services.knowledge.knowledge_review import validate_knowledge_review

        errors.extend(validate_knowledge_review(review))

    errors.extend(validate_corroboration_sources(snapshot))
    return not errors, errors


def _evidence_exists(snapshot: KnowledgeSnapshot, evidence_id: str) -> bool:
    return any(
        str(record.get("id") or record.get("evidence_id") or "") == evidence_id
        for record in snapshot.evidence
    )


def _evidence_source_type(snapshot: KnowledgeSnapshot, evidence_id: str) -> str:
    for record in snapshot.evidence:
        if str(record.get("id") or record.get("evidence_id") or "") == evidence_id:
            return str(record.get("sourceType") or record.get("source_type") or "")
    for record in getattr(snapshot, "source_artifacts", ()) or ():
        if str(record.get("source_id") or "") == evidence_id:
            return str(record.get("source_type") or "")
    return ""


def _evidence_source_id(snapshot: KnowledgeSnapshot, evidence_id: str) -> str:
    for record in snapshot.evidence:
        if str(record.get("id") or record.get("evidence_id") or "") == evidence_id:
            return str(record.get("source_id") or "")
    return ""
