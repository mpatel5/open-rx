"""Cross-source validation for governed substance-related knowledge."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.snapshot import KnowledgeSnapshot
from backend.services.knowledge.sources.models import SafetySignal
from backend.services.knowledge.substance_related_risk.registry import SUBSTANCE_RISK_FAMILY
from backend.services.knowledge.substance_related_risk.validation import (
    FORBIDDEN_SCREENING_DIAGNOSIS_FIELDS,
    validate_substance_risk_snapshot as _validate_core_snapshot,
)

FORBIDDEN_RUNTIME_ONLY_EVIDENCE = frozenset({"openfda_drug_event"})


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
    for field in (
        "official_source_url",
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


def validate_substance_evidence_snapshot(snapshot: KnowledgeSnapshot) -> tuple[bool, list[str]]:
    ok, errors = _validate_core_snapshot(snapshot)
    evidence_ids = {str(record.get("id") or record.get("evidence_id") or "") for record in snapshot.evidence}
    pathway_ids = {
        str(record.get("pathway_id") or record.get("id") or "")
        for record in getattr(snapshot, "intervention_pathways", ())
    }
    instrument_ids = {
        str(record.get("instrument_id") or record.get("id") or "")
        for record in snapshot.screening_instruments
    }
    artifact_ids = {
        str(record.get("source_id") or "")
        for record in getattr(snapshot, "source_artifacts", ())
    }

    for record in snapshot.evidence:
        errors.extend(validate_evidence_record(record))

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
        instrument_id = str(instrument.get("instrument_id") or instrument.get("id") or "")
        if instrument.get("active") and str(instrument.get("license_status") or "") != "approved":
            errors.append(f"screening_missing_license_review:{instrument_id}")
        for forbidden in FORBIDDEN_SCREENING_DIAGNOSIS_FIELDS:
            if forbidden in instrument:
                errors.append(f"screening_diagnosis_field:{instrument_id}:{forbidden}")

    for pathway in getattr(snapshot, "intervention_pathways", ()) or ():
        pathway_id = str(pathway.get("pathway_id") or pathway.get("id") or "")
        if not (pathway.get("source_refs") or []):
            errors.append(f"pathway_missing_source_provenance:{pathway_id}")

    return not errors, errors


def _evidence_source_type(snapshot: KnowledgeSnapshot, evidence_id: str) -> str:
    for record in snapshot.evidence:
        if str(record.get("id") or record.get("evidence_id") or "") == evidence_id:
            return str(record.get("sourceType") or record.get("source_type") or "")
    for record in getattr(snapshot, "source_artifacts", ()) or ():
        if str(record.get("source_id") or "") == evidence_id:
            return str(record.get("source_type") or "")
    return ""
