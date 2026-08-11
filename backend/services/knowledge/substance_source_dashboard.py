"""Knowledge Management dashboard for substance_related_risk source registry."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.knowledge.sources.substance_related_risk.registry import load_registry

SNAPSHOT_ROOT = PROJECT_ROOT / "data" / "knowledge_snapshots" / "snapshots"
SUBSTANCE_SNAPSHOT_PREFIX = "snap_"


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _index_snapshot_evidence_refs() -> dict[str, set[str]]:
    """Map official_source_url and content_hash to snapshot ids referencing them."""
    by_url: dict[str, set[str]] = {}
    by_hash: dict[str, set[str]] = {}
    if not SNAPSHOT_ROOT.exists():
        return {"urls": by_url, "hashes": by_hash}
    for snapshot_dir in SNAPSHOT_ROOT.iterdir():
        if not snapshot_dir.is_dir():
            continue
        if "substance" not in snapshot_dir.name:
            continue
        artifacts_dir = snapshot_dir / "source_artifacts"
        if not artifacts_dir.exists():
            continue
        snapshot_id = snapshot_dir.name
        for artifact_path in artifacts_dir.glob("*.json"):
            payload = _load_json(artifact_path)
            url = str(payload.get("official_source_url") or "").rstrip("/")
            digest = str(payload.get("content_hash") or "")
            if url:
                by_url.setdefault(url, set()).add(snapshot_id)
            if digest:
                by_hash.setdefault(digest, set()).add(snapshot_id)
    return {"urls": by_url, "hashes": by_hash}


def _evidence_admission_status(
    record: dict[str, Any],
    *,
    snapshot_refs: dict[str, dict[str, set[str]]],
) -> str:
    if int(record.get("candidate_records_created") or 0) > 0:
        return "candidates_created"
    url = str(record.get("official_source_url") or "").rstrip("/")
    digest = str(record.get("content_hash") or "")
    snapshot_ids = set()
    if url:
        snapshot_ids.update(snapshot_refs["urls"].get(url, set()))
    if digest:
        snapshot_ids.update(snapshot_refs["hashes"].get(digest, set()))
    if snapshot_ids:
        return "admitted_to_staging"
    if str(record.get("import_method") or "") == "manual":
        return "manual_intake_pending"
    if record.get("full_content_stored"):
        return "artifact_registered"
    if record.get("registry_only"):
        return "registry_only"
    return "not_admitted"


def _serialize_record(
    record: dict[str, Any],
    *,
    snapshot_refs: dict[str, dict[str, set[str]]],
) -> dict[str, Any]:
    url = str(record.get("official_source_url") or "").rstrip("/")
    digest = str(record.get("content_hash") or "")
    snapshot_ids = sorted(
        set(snapshot_refs["urls"].get(url, set())) | set(snapshot_refs["hashes"].get(digest, set()))
    )
    import_method = str(record.get("import_method") or "automated_sync")
    return {
        "sourceId": record.get("source_id"),
        "sourceType": record.get("source_type"),
        "manualIntakeSourceType": record.get("manual_intake_source_type"),
        "title": record.get("title"),
        "publisher": record.get("publisher"),
        "officialSourceUrl": record.get("official_source_url"),
        "resolvedUrl": record.get("resolved_url"),
        "documentIdentifier": record.get("document_identifier"),
        "documentVersion": record.get("document_version"),
        "publicationDate": record.get("publication_date"),
        "contentHash": record.get("content_hash"),
        "mediaType": record.get("media_type"),
        "localArtifactPath": record.get("local_artifact_path"),
        "fullContentStored": bool(record.get("full_content_stored")),
        "registryOnly": bool(record.get("registry_only")),
        "licenseStatus": record.get("license_status"),
        "thirdPartyContentStatus": record.get("third_party_content_status"),
        "publicDomainStatus": record.get("public_domain_status"),
        "reviewStatus": record.get("review_status"),
        "active": bool(record.get("active")),
        "executable": record.get("executable"),
        "importMethod": import_method,
        "importedAt": record.get("imported_at") or record.get("retrieved_at"),
        "linkedExistingArtifact": bool(record.get("linked_existing_artifact")),
        "candidateRecordsCreated": int(record.get("candidate_records_created") or 0),
        "evidenceAdmissionStatus": _evidence_admission_status(record, snapshot_refs=snapshot_refs),
        "evidenceAdmissionLabel": _evidence_admission_label(
            _evidence_admission_status(record, snapshot_refs=snapshot_refs)
        ),
        "snapshotIds": snapshot_ids,
        "tipIdentifier": record.get("tip_identifier"),
        "publicationIdentifier": record.get("publication_identifier"),
    }


def _evidence_admission_label(status: str) -> str:
    return {
        "not_admitted": "Not admitted",
        "artifact_registered": "Artifact registered",
        "registry_only": "Registry only",
        "manual_intake_pending": "Manual intake — pending extraction",
        "admitted_to_staging": "Admitted to staging snapshot",
        "candidates_created": "Candidate records created",
    }.get(status, status.replace("_", " ").title())


def list_substance_intake_for_dashboard(
    *,
    import_method: str | None = None,
    review_status: str | None = None,
    registry_path: Path | None = None,
) -> dict[str, Any]:
    registry = load_registry(registry_path)
    snapshot_refs = _index_snapshot_evidence_refs()
    records = [
        _serialize_record(record, snapshot_refs=snapshot_refs)
        for record in registry.get("records") or []
    ]
    if import_method:
        records = [row for row in records if row.get("importMethod") == import_method]
    if review_status:
        records = [row for row in records if row.get("reviewStatus") == review_status]

    manual = [row for row in records if row.get("importMethod") == "manual"]
    automated = [row for row in records if row.get("importMethod") != "manual"]
    needs_review = [row for row in records if row.get("reviewStatus") == "needs_review"]
    pending_extraction = [
        row for row in records if row.get("evidenceAdmissionStatus") == "manual_intake_pending"
    ]

    return {
        "clinicalDomain": registry.get("clinical_domain"),
        "syncedAt": registry.get("synced_at"),
        "summary": {
            "total": len(records),
            "manual": len(manual),
            "automated": len(automated),
            "needs_review": len(needs_review),
            "pending_extraction": len(pending_extraction),
            "admitted_to_staging": len(
                [row for row in records if row.get("evidenceAdmissionStatus") == "admitted_to_staging"]
            ),
        },
        "records": sorted(records, key=lambda row: (row.get("importMethod") != "manual", row.get("title") or "")),
        "lastSyncReport": registry.get("last_sync_report"),
        "lastManualIntakeReport": registry.get("last_manual_intake_report"),
    }


def get_substance_intake_record(source_id: str, *, registry_path: Path | None = None) -> dict[str, Any]:
    registry = load_registry(registry_path)
    snapshot_refs = _index_snapshot_evidence_refs()
    for record in registry.get("records") or []:
        if str(record.get("source_id") or "") == source_id:
            return _serialize_record(record, snapshot_refs=snapshot_refs)
    raise FileNotFoundError(f"substance_intake_record_not_found:{source_id}")
