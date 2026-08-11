"""Immutable local storage for governed source artifacts."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.knowledge.sources.models import SourceArtifact

DEFAULT_ARTIFACT_ROOT = (
    PROJECT_ROOT / "data" / "knowledge_sources" / "artifacts"
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def content_hash_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _extension_for_media_type(media_type: str) -> str:
    lowered = str(media_type or "").lower()
    if lowered.endswith("json"):
        return ".json"
    if lowered in {"text/html", "application/xhtml+xml"}:
        return ".html"
    if lowered == "application/pdf":
        return ".pdf"
    return ".bin"


def content_hash_json(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return content_hash_bytes(encoded)


def store_artifact(
    *,
    source_id: str,
    source_type: str,
    official_source_url: str,
    publisher: str,
    document_identifier: str,
    document_version: str,
    media_type: str,
    payload: bytes,
    license_metadata: dict[str, Any] | None = None,
    publication_date: str | None = None,
    effective_date: str | None = None,
    artifact_root: Path | None = None,
) -> SourceArtifact:
    root = artifact_root or DEFAULT_ARTIFACT_ROOT
    digest = content_hash_bytes(payload)
    relative_dir = Path(source_type) / document_identifier / document_version
    target_dir = root / relative_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    extension = _extension_for_media_type(media_type)
    local_path = target_dir / f"{digest[:16]}{extension}"
    if not local_path.exists():
        local_path.write_bytes(payload)
    try:
        local_artifact_path = str(local_path.relative_to(PROJECT_ROOT))
    except ValueError:
        local_artifact_path = str(local_path)
    return SourceArtifact(
        source_id=source_id,
        source_type=source_type,
        official_source_url=official_source_url,
        publisher=publisher,
        document_identifier=document_identifier,
        document_version=document_version,
        publication_date=publication_date,
        effective_date=effective_date,
        retrieved_at=utc_now_iso(),
        content_hash=digest,
        media_type=media_type,
        local_artifact_path=local_artifact_path,
        license_metadata=dict(license_metadata or {}),
    )


def load_artifact_bytes(artifact: SourceArtifact, *, artifact_root: Path | None = None) -> bytes:
    root = artifact_root or DEFAULT_ARTIFACT_ROOT
    path = PROJECT_ROOT / artifact.local_artifact_path
    if not path.exists():
        path = root / artifact.local_artifact_path
    return path.read_bytes()
