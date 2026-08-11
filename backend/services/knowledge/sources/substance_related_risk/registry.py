"""Persist governed substance-related official source registry manifests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.knowledge.sources.artifact_store import utc_now_iso
from backend.services.knowledge.sources.substance_related_risk.validation import (
    CLINICAL_DOMAIN,
    registry_record_complete,
)

DEFAULT_REGISTRY_PATH = (
    PROJECT_ROOT
    / "data"
    / "knowledge_sources"
    / "manifests"
    / "substance_related_risk"
    / "registry_v1.json"
)


def load_registry(path: Path | None = None) -> dict[str, Any]:
    registry_path = path or DEFAULT_REGISTRY_PATH
    if not registry_path.exists():
        return {
            "registry_version": "1",
            "clinical_domain": CLINICAL_DOMAIN,
            "synced_at": None,
            "records": [],
        }
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    payload.setdefault("records", [])
    return payload


def save_registry(payload: dict[str, Any], *, path: Path | None = None, dry_run: bool = False) -> None:
    registry_path = path or DEFAULT_REGISTRY_PATH
    payload = dict(payload)
    payload["clinical_domain"] = CLINICAL_DOMAIN
    payload["synced_at"] = utc_now_iso()
    errors: list[str] = []
    for record in payload.get("records") or []:
        errors.extend(registry_record_complete(record))
    if errors:
        raise ValueError(";".join(errors))
    if dry_run:
        return
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def index_registry_records(registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for record in registry.get("records") or []:
        source_id = str(record.get("source_id") or "")
        if source_id:
            indexed[source_id] = record
    return indexed


def hash_index(registry: dict[str, Any]) -> dict[str, list[str]]:
    by_hash: dict[str, list[str]] = {}
    for record in registry.get("records") or []:
        digest = str(record.get("content_hash") or "")
        source_id = str(record.get("source_id") or "")
        if digest and source_id:
            by_hash.setdefault(digest, []).append(source_id)
    return by_hash
