"""Production openFDA sync provenance helpers for governed snapshot artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.knowledge.sources.artifact_store import content_hash_bytes, load_artifact_bytes
from backend.services.knowledge.sources.models import SourceArtifact

PRODUCTION_SYNC_PIPELINE = "openfda_label_sync"
PRODUCTION_SYNC_PROVENANCE = "production_offline_sync"
FORBIDDEN_ARTIFACT_PATH_PREFIXES = (
    "tests/fixtures/",
)


def artifact_to_snapshot_record(artifact: SourceArtifact) -> dict[str, Any]:
    """Serialize a sync-produced artifact for snapshot source_artifacts without secrets."""
    payload = artifact.to_dict()
    serialized = json.dumps(payload)
    if "api_key" in serialized.lower():
        raise ValueError("artifact_serialization_contains_api_key")
    return payload


def verify_production_artifact(
    artifact: SourceArtifact | dict[str, Any],
    *,
    artifact_root: Path | None = None,
) -> dict[str, Any]:
    """
    Verify that an artifact was produced by the production sync pipeline and that
    its stored content hash matches the immutable artifact bytes.
    """
    record = artifact.to_dict() if isinstance(artifact, SourceArtifact) else dict(artifact)
    license_metadata = dict(record.get("license_metadata") or {})
    local_path = str(record.get("local_artifact_path") or "")
    errors: list[str] = []

    if license_metadata.get("sync_pipeline") != PRODUCTION_SYNC_PIPELINE:
        errors.append("artifact_not_produced_by_sync_pipeline")
    if license_metadata.get("sync_provenance") != PRODUCTION_SYNC_PROVENANCE:
        errors.append("artifact_missing_production_provenance")
    if any(local_path.startswith(prefix) for prefix in FORBIDDEN_ARTIFACT_PATH_PREFIXES):
        errors.append("artifact_uses_test_fixture_path")
    if not str(record.get("content_hash") or ""):
        errors.append("artifact_missing_content_hash")
    if not license_metadata.get("query_definition"):
        errors.append("artifact_missing_query_definition")

    hash_matches = False
    artifact_exists = False
    if local_path:
        absolute = PROJECT_ROOT / local_path
        if absolute.exists():
            artifact_exists = True
            digest = content_hash_bytes(absolute.read_bytes())
            hash_matches = digest == str(record.get("content_hash") or "")
            if not hash_matches:
                errors.append("artifact_content_hash_mismatch")

    serialized = json.dumps(record)
    if "api_key" in serialized.lower():
        errors.append("artifact_contains_api_key_reference")

    return {
        "valid": not errors,
        "errors": errors,
        "artifact_exists": artifact_exists,
        "content_hash_matches": hash_matches,
        "sync_pipeline": license_metadata.get("sync_pipeline"),
        "sync_provenance": license_metadata.get("sync_provenance"),
        "query_definition": license_metadata.get("query_definition") or {},
    }


def load_sync_artifact_bytes(
    artifact: SourceArtifact | dict[str, Any],
    *,
    artifact_root: Path | None = None,
) -> bytes:
    if isinstance(artifact, SourceArtifact):
        return load_artifact_bytes(artifact, artifact_root=artifact_root)
    model = SourceArtifact(
        source_id=str(artifact.get("source_id") or ""),
        source_type=str(artifact.get("source_type") or ""),
        official_source_url=str(artifact.get("official_source_url") or ""),
        publisher=str(artifact.get("publisher") or ""),
        document_identifier=str(artifact.get("document_identifier") or ""),
        document_version=str(artifact.get("document_version") or ""),
        retrieved_at=str(artifact.get("retrieved_at") or ""),
        content_hash=str(artifact.get("content_hash") or ""),
        media_type=str(artifact.get("media_type") or ""),
        local_artifact_path=str(artifact.get("local_artifact_path") or ""),
        license_metadata=dict(artifact.get("license_metadata") or {}),
        effective_date=artifact.get("effective_date"),
    )
    return load_artifact_bytes(model, artifact_root=artifact_root)
