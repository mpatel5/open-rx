"""Audit metadata captured when a finding is emitted."""

from __future__ import annotations

from typing import Any

from backend.models.finding import Evidence
from backend.services.reports.evidence_metadata import utc_now_iso

TRIGGER_CONTEXT_KEYS = (
    "matched_condition",
    "matched_value",
    "child_pugh_class",
    "child_pugh_score",
    "hepatic_severity",
    "renal_value",
    "metric_used",
    "dialysis_type",
    "allergy",
    "action",
    "pregnancy_trimester",
    "lab_summary",
    "trigger_display",
)


def evidence_snapshot(evidence: list[Evidence]) -> list[dict[str, Any]]:
    return [item.to_dict() for item in evidence]


def source_version_from_catalog(catalog: dict | None) -> int | str | None:
    if not catalog:
        return None
    if "catalog_version" in catalog:
        return catalog["catalog_version"]
    if "manifest_version" in catalog:
        return catalog["manifest_version"]
    defaults = catalog.get("evidence_defaults") or {}
    return defaults.get("last_reviewed")


def retrieved_at_from_evidence(evidence: list[Evidence]) -> str | None:
    for item in evidence:
        if item.retrieved_at:
            return item.retrieved_at
    for item in evidence:
        if item.last_updated:
            return item.last_updated
    return None


def build_patient_context_used(
    patient_context: dict | None,
    *,
    extra: dict | None = None,
    legacy_fields: dict | None = None,
) -> dict[str, Any] | None:
    merged: dict[str, Any] = {}
    for source in (patient_context, extra, legacy_fields):
        if not source:
            continue
        for key in TRIGGER_CONTEXT_KEYS:
            value = source.get(key)
            if value is not None and value != "":
                merged[key] = value
        if source is patient_context:
            for key, value in source.items():
                if value is not None and value != "":
                    merged.setdefault(key, value)
    return merged or None


def recommendation_path(
    *,
    match_type: str | None,
    rule_id: str | None,
    engine: str | None,
) -> str:
    if rule_id and match_type:
        return f"{match_type}:{rule_id}"
    if rule_id:
        return f"rule:{rule_id}"
    if match_type and engine:
        return f"{match_type}:{engine}"
    if match_type:
        return match_type
    return engine or "unknown"


def build_audit_metadata(
    *,
    rule_id: str | None,
    engine: str | None,
    match_type: str | None,
    evidence: list[Evidence],
    patient_context: dict | None = None,
    extra: dict | None = None,
    legacy_fields: dict | None = None,
    catalog: dict | None = None,
    recommendation_path_value: str | None = None,
    emitted_at: str | None = None,
    retrieval: dict[str, Any] | None = None,
) -> dict[str, Any]:
    audit: dict[str, Any] = {
        "rule_id": rule_id,
        "engine": engine,
        "match_type": match_type,
        "patient_context_used": build_patient_context_used(
            patient_context,
            extra=extra,
            legacy_fields=legacy_fields,
        ),
        "evidence_snapshot": evidence_snapshot(evidence),
        "emitted_at": emitted_at or utc_now_iso(),
        "recommendation_path": recommendation_path_value or recommendation_path(
            match_type=match_type,
            rule_id=rule_id,
            engine=engine,
        ),
    }
    source_version = source_version_from_catalog(catalog)
    if source_version is not None:
        audit["source_version"] = source_version
    retrieved_at = retrieved_at_from_evidence(evidence)
    if retrieved_at:
        audit["retrieved_at"] = retrieved_at
    if retrieval:
        audit["retrieval"] = retrieval
    return audit


def build_retrieval_audit(
    *,
    route_id: str | None,
    route_evidence: list[dict] | None = None,
    used_evidence: dict | None = None,
    index_version: str | None = None,
    retriever: str = "sqlite_embedding",
) -> dict[str, Any] | None:
    if not route_id:
        return None

    route_evidence = route_evidence or []
    retrieved_scores = [
        float(item["similarity"])
        for item in route_evidence
        if item.get("similarity") is not None
    ]
    used_scores: list[float] = []
    if used_evidence and used_evidence.get("similarity") is not None:
        used_scores = [float(used_evidence["similarity"])]
    elif retrieved_scores:
        used_scores = retrieved_scores[:1]

    payload: dict[str, Any] = {
        "route": route_id,
        "chunks_retrieved": len(route_evidence),
        "chunks_used": len(used_scores),
        "similarity_scores": used_scores or retrieved_scores[:3],
        "retriever": retriever,
    }
    if index_version:
        payload["index_version"] = index_version
    return payload


def audit_from_legacy(
    entry: dict,
    *,
    engine: str | None = None,
    evidence: list[Evidence] | None = None,
) -> dict[str, Any]:
    if entry.get("audit"):
        return dict(entry["audit"])

    metadata = entry.get("evidence_metadata") or {}
    evidence_items = entry.get("evidence") or []
    snapshot = evidence_snapshot(evidence) if evidence else [
        item for item in evidence_items
        if isinstance(item, dict)
    ]
    retrieved_at = retrieved_at_from_evidence(evidence or []) or metadata.get("retrieved_at") or metadata.get("last_updated")

    audit = build_audit_metadata(
        rule_id=entry.get("rule_id"),
        engine=engine or entry.get("engine"),
        match_type=entry.get("match_type"),
        evidence=evidence or [],
        extra={key: entry[key] for key in TRIGGER_CONTEXT_KEYS if entry.get(key)},
        recommendation_path_value=recommendation_path(
            match_type=entry.get("match_type"),
            rule_id=entry.get("rule_id"),
            engine=engine or entry.get("engine"),
        ),
        emitted_at=metadata.get("retrieved_at") or utc_now_iso(),
    )
    if snapshot:
        audit["evidence_snapshot"] = snapshot
    if retrieved_at:
        audit["retrieved_at"] = retrieved_at
    return audit
