"""Synchronize governed substance-related official source materials."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from backend.paths import PROJECT_ROOT
from backend.services.knowledge.sources.artifact_store import content_hash_bytes, store_artifact, utc_now_iso
from backend.services.knowledge.sources.http_client import GovernedHttpClient, HttpClientConfig
from backend.services.knowledge.sources.substance_related_risk.catalog import (
    DEFAULT_CATALOG_PATH,
    load_source_catalog,
)
from backend.services.knowledge.sources.substance_related_risk.discovery import (
    FDA_INDEX_URL,
    assert_resolved_official_domain,
    discover_fda_safety_communications,
)
from backend.services.knowledge.sources.substance_related_risk.registry import (
    DEFAULT_REGISTRY_PATH,
    hash_index,
    index_registry_records,
    load_registry,
    save_registry,
)
from backend.services.knowledge.sources.substance_related_risk.validation import (
    CLINICAL_DOMAIN,
    assert_https_official_url,
    infer_media_type,
)

DEFAULT_ARTIFACT_ROOT = (
    PROJECT_ROOT / "data" / "knowledge_sources" / "artifacts" / "substance_related_risk"
)

MIN_HTML_BYTES = 32
MIN_PDF_BYTES = 1024


@dataclass
class SubstanceSourceSyncReport:
    downloaded: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    duplicates: list[dict[str, Any]] = field(default_factory=list)
    changed_versions: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    candidate_records_created: int = 0

    def inventory(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for item in self.downloaded:
            rows.append(
                {
                    "publisher": item.get("publisher"),
                    "title": item.get("title"),
                    "official_url": item.get("official_source_url"),
                    "artifact_type": item.get("media_type"),
                    "publication_version_date": item.get("document_version"),
                    "content_hash": item.get("content_hash"),
                    "local_artifact_path": item.get("local_artifact_path"),
                    "license_status": item.get("license_status"),
                    "review_status": item.get("review_status"),
                    "candidate_records_created": item.get("candidate_records_created", 0),
                }
            )
        return rows

    def to_dict(self) -> dict[str, Any]:
        return {
            "downloaded_count": len(self.downloaded),
            "skipped_count": len(self.skipped),
            "duplicate_count": len(self.duplicates),
            "changed_version_count": len(self.changed_versions),
            "error_count": len(self.errors),
            "candidate_records_created": self.candidate_records_created,
            "inventory": self.inventory(),
            "downloaded": self.downloaded,
            "skipped": self.skipped,
            "duplicates": self.duplicates,
            "changed_versions": self.changed_versions,
            "errors": self.errors,
        }


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")
    return slug[:96] or "document"


def _validate_payload_size(*, media_type: str, payload: bytes, source_id: str) -> None:
    if media_type == "application/pdf" and len(payload) < MIN_PDF_BYTES:
        raise ValueError(f"substance_source_pdf_too_small:{source_id}")
    if media_type.startswith("text/html") and len(payload) < MIN_HTML_BYTES:
        raise ValueError(f"substance_source_html_too_small:{source_id}")


def _build_registry_record(
    *,
    entry: dict[str, Any],
    artifact: Any | None,
    resolved_url: str | None,
) -> dict[str, Any]:
    license_metadata = dict(entry.get("license_metadata") or {})
    record = {
        "source_id": entry["source_id"],
        "source_type": entry.get("source_type") or "external_reference",
        "publisher": entry.get("publisher") or entry.get("publisher_key"),
        "title": entry.get("title") or entry["source_id"],
        "official_source_url": entry.get("official_source_url"),
        "resolved_url": resolved_url or entry.get("official_source_url"),
        "document_identifier": entry.get("document_identifier")
        or _slugify(entry.get("title") or entry["source_id"]),
        "document_version": entry.get("document_version") or utc_now_iso()[:10],
        "publication_date": entry.get("publication_date"),
        "effective_date": entry.get("effective_date"),
        "retrieved_at": utc_now_iso(),
        "content_hash": (
            artifact.content_hash
            if artifact
            else entry.get("content_hash")
            or content_hash_bytes(
                f"{entry.get('official_source_url')}:{entry.get('document_version')}".encode("utf-8")
            )
        ),
        "media_type": artifact.media_type if artifact else entry.get("media_type", "text/html"),
        "local_artifact_path": artifact.local_artifact_path if artifact else None,
        "full_content_stored": artifact is not None,
        "registry_only": bool(entry.get("registry_only")),
        "license_status": license_metadata.get("license_status")
        or entry.get("license_status", "pending_review"),
        "attribution_requirements": list(
            license_metadata.get("attribution_requirements")
            or entry.get("attribution_requirements")
            or []
        ),
        "third_party_content_status": license_metadata.get("third_party_content_status")
        or entry.get("third_party_content_status"),
        "review_status": "needs_review",
        "clinical_domain": CLINICAL_DOMAIN,
        "active": False,
        "executable": False if entry.get("publisher_key") == "samhsa.gov" else None,
        "candidate_records_created": 0,
    }
    for optional in (
        "clinical_validation_status",
        "implementation_status",
        "content_status",
        "instrument_id",
        "pathway_id",
    ):
        if entry.get(optional) is not None:
            record[optional] = entry.get(optional)
    return {key: value for key, value in record.items() if value is not None}


def _merge_catalog_with_discovery(
    catalog: dict[str, Any],
    *,
    discover_fda: bool,
    fetcher: Callable[[str], tuple[bytes, str, dict[str, str]]],
) -> list[dict[str, Any]]:
    documents = [dict(entry) for entry in catalog.get("documents") or []]
    if not discover_fda:
        return documents
    try:
        body, resolved_url, headers = fetcher(FDA_INDEX_URL)
        discovered = discover_fda_safety_communications(body.decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 - surfaced in sync report
        return documents
    existing_urls = {
        str(entry.get("official_source_url") or "").rstrip("/")
        for entry in documents
        if entry.get("official_source_url")
    }
    for item in discovered:
        url = str(item.get("official_source_url") or "").rstrip("/")
        if url in existing_urls:
            continue
        documents.append(
            {
                "source_id": item["source_id"],
                "source_type": "fda/safety_communications",
                "publisher_key": "fda.gov",
                "publisher": "U.S. Food and Drug Administration (FDA)",
                "title": item["title"],
                "official_source_url": item["official_source_url"],
                "document_identifier": item["document_identifier"],
                "document_version": utc_now_iso()[:10],
                "license_status": "public_domain_us_government",
                "discovered_from_index": True,
            }
        )
        existing_urls.add(url)
    return documents


def sync_substance_source_catalog(
    *,
    catalog_path: Path | None = None,
    registry_path: Path | None = None,
    artifact_root: Path | None = None,
    http_client: GovernedHttpClient | None = None,
    dry_run: bool = False,
    discover_fda: bool = True,
) -> SubstanceSourceSyncReport:
    catalog = load_source_catalog(catalog_path)
    registry = load_registry(registry_path)
    existing_by_id = index_registry_records(registry)
    existing_by_hash = hash_index(registry)
    client = http_client or GovernedHttpClient(HttpClientConfig(require_https=True))
    root = artifact_root or DEFAULT_ARTIFACT_ROOT
    report = SubstanceSourceSyncReport()

    def _fetch(url: str) -> tuple[bytes, str, dict[str, str]]:
        response = client.get(url)
        return response.body, response.url, response.headers

    documents = _merge_catalog_with_discovery(catalog, discover_fda=discover_fda, fetcher=_fetch)
    updated_records = list(registry.get("records") or [])

    for entry in documents:
        source_id = str(entry.get("source_id") or "")
        publisher_key = str(entry.get("publisher_key") or "")
        official_url = str(entry.get("official_source_url") or "")
        try:
            if entry.get("registry_only"):
                record = _build_registry_record(entry=entry, artifact=None, resolved_url=official_url)
                if source_id in existing_by_id and existing_by_id[source_id].get("content_hash") == record.get(
                    "content_hash"
                ):
                    report.skipped.append({"source_id": source_id, "reason": "registry_entry_unchanged"})
                    continue
                updated_records = [item for item in updated_records if item.get("source_id") != source_id]
                updated_records.append(record)
                report.downloaded.append(record)
                continue

            if not official_url:
                report.skipped.append({"source_id": source_id, "reason": "missing_official_url"})
                continue

            assert_https_official_url(official_url, publisher=publisher_key)
            payload, resolved_url, headers = _fetch(official_url)
            assert_resolved_official_domain(
                official_source_url=official_url,
                resolved_url=resolved_url,
                publisher_key=publisher_key,
            )
            media_type = infer_media_type(content_type=headers.get("content-type"), url=resolved_url)
            _validate_payload_size(media_type=media_type, payload=payload, source_id=source_id)

            artifact = store_artifact(
                source_id=source_id,
                source_type=str(entry.get("source_type") or "unknown"),
                official_source_url=official_url,
                publisher=str(entry.get("publisher") or publisher_key),
                document_identifier=str(
                    entry.get("document_identifier") or _slugify(entry.get("title") or source_id)
                ),
                document_version=str(entry.get("document_version") or utc_now_iso()[:10]),
                media_type=media_type,
                payload=payload,
                license_metadata=dict(entry.get("license_metadata") or {}),
                publication_date=entry.get("publication_date"),
                effective_date=entry.get("effective_date"),
                artifact_root=root,
            )

            duplicate_ids = [
                existing_id
                for existing_id in existing_by_hash.get(artifact.content_hash, [])
                if existing_id != source_id
            ]
            if duplicate_ids:
                report.duplicates.append(
                    {
                        "source_id": source_id,
                        "content_hash": artifact.content_hash,
                        "duplicate_source_ids": duplicate_ids,
                    }
                )

            prior = existing_by_id.get(source_id)
            if prior and prior.get("content_hash") and prior.get("content_hash") != artifact.content_hash:
                report.changed_versions.append(
                    {
                        "source_id": source_id,
                        "previous_hash": prior.get("content_hash"),
                        "new_hash": artifact.content_hash,
                    }
                )
                entry = dict(entry)
                entry["document_version"] = utc_now_iso()[:10]

            if (
                prior
                and prior.get("content_hash") == artifact.content_hash
                and prior.get("local_artifact_path") == artifact.local_artifact_path
            ):
                report.skipped.append({"source_id": source_id, "reason": "unchanged_content_hash"})
                continue

            record = _build_registry_record(entry=entry, artifact=artifact, resolved_url=resolved_url)
            updated_records = [item for item in updated_records if item.get("source_id") != source_id]
            updated_records.append(record)
            report.downloaded.append(record)
            existing_by_hash.setdefault(artifact.content_hash, []).append(source_id)
            existing_by_id[source_id] = record
        except Exception as exc:  # noqa: BLE001 - collected for operator report
            report.errors.append({"source_id": source_id, "error": str(exc)})

    registry["records"] = updated_records
    registry["last_sync_report"] = {
        "downloaded_count": len(report.downloaded),
        "skipped_count": len(report.skipped),
        "duplicate_count": len(report.duplicates),
        "changed_version_count": len(report.changed_versions),
        "error_count": len(report.errors),
        "errors": report.errors,
        "skipped": report.skipped,
        "duplicates": report.duplicates,
        "changed_versions": report.changed_versions,
        "candidate_records_created": report.candidate_records_created,
    }
    if not dry_run:
        save_registry(registry, path=registry_path or DEFAULT_REGISTRY_PATH, dry_run=False)
        report_path = (registry_path or DEFAULT_REGISTRY_PATH).parent / "last_sync_report.json"
        report_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return report
