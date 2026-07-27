"""Normalize clinical evidence to sourceId-only references."""

from __future__ import annotations

from typing import Any

from backend.services.evidence.knowledge_source_registry import (
    knowledge_source_as_provenance,
    normalize_evidence_source_id,
    resolve_knowledge_source,
)
from backend.services.evidence.guideline_registry import infer_source_id

_URL_FIELDS = frozenset({
    "originalSourceUrl",
    "original_source_url",
    "canonicalUrl",
    "canonical_url",
    "navigationUrl",
    "navigation_url",
})


def normalize_evidence_record(record: dict[str, Any] | None) -> dict[str, Any]:
    """Strip embedded URLs from evidence; keep sourceId and clinical fields only."""
    if not record:
        return {}

    out = {key: value for key, value in dict(record).items() if key not in _URL_FIELDS and value is not None}

    title = str(
        out.get("sourceTitle")
        or out.get("source_title")
        or out.get("source")
        or ""
    )
    organization = str(out.get("organization") or "")
    source_id = normalize_evidence_source_id(
        out.get("sourceId") or out.get("source_id"),
        title=title,
        organization=organization,
    )
    if source_id:
        out["sourceId"] = source_id
        out.pop("source_id", None)

    return out


def resolve_evidence_provenance(record: dict[str, Any] | None) -> dict[str, Any]:
    """Resolve full provenance from Knowledge Source Registry for display."""
    normalized = normalize_evidence_record(record)
    source_id = normalized.get("sourceId")
    source = resolve_knowledge_source(source_id)
    if not source:
        return normalized

    resolved = knowledge_source_as_provenance(source)
    resolved.update({key: value for key, value in normalized.items() if key not in resolved})
    return resolved


# Backward-compatible alias used during migration.
def normalize_evidence_provenance(record: dict[str, Any] | None) -> dict[str, Any]:
    return resolve_evidence_provenance(record)
