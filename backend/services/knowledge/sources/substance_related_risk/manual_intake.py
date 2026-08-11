"""Governed manual intake for substance-related official sources blocked from automated sync."""

from __future__ import annotations

import json
import mimetypes
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from backend.services.knowledge.sources.artifact_store import content_hash_bytes, store_artifact, utc_now_iso
from backend.services.knowledge.sources.substance_related_risk.registry import (
    DEFAULT_REGISTRY_PATH,
    hash_index,
    index_registry_records,
    load_registry,
    save_registry,
)
from backend.services.knowledge.sources.substance_related_risk.sync import (
    DEFAULT_ARTIFACT_ROOT,
    _build_registry_record,
    _validate_payload_size,
)
from backend.services.knowledge.sources.substance_related_risk.validation import assert_https_official_url

ManualIntakeStatus = Literal["imported", "duplicate", "changed_version", "dry_run"]

SUPPORTED_MEDIA_TYPES = frozenset({"application/pdf", "text/html"})

APPROVED_PUBLISHERS = {
    "CDC": {
        "publisher_key": "cdc.gov",
        "display_name": "Centers for Disease Control and Prevention (CDC)",
        "license_status": "public_domain_us_government",
        "public_domain_status": "us_government_work",
        "attribution_requirements": [
            "Cite the Centers for Disease Control and Prevention (CDC) as the source."
        ],
        "third_party_content_status": None,
    },
    "SAMHSA": {
        "publisher_key": "samhsa.gov",
        "display_name": "Substance Abuse and Mental Health Services Administration (SAMHSA)",
        "license_status": "pending_review",
        "public_domain_status": "mixed_government_and_third_party_review_required",
        "attribution_requirements": [
            "Cite SAMHSA as the source publication.",
            "Do not imply SAMHSA endorsement of OpenRx.",
        ],
        "third_party_content_status": "review_required_for_embedded_materials",
    },
}

APPROVED_SOURCE_TYPES: dict[str, dict[str, Any]] = {
    "cdc_guideline": {
        "source_type": "cdc/opioid_guideline",
        "publisher": "CDC",
        "source_id": "cdc_opioid_prescribing_guideline_manual",
        "default_title": "CDC Clinical Practice Guideline for Prescribing Opioids for Pain",
        "default_document_identifier": "opioid_prescribing_guideline",
        "allowed_url_hosts": ("www.cdc.gov",),
        "allowed_url_patterns": (
            re.compile(r"/overdose-prevention/hcp/clinical-guidance", re.I),
            re.compile(r"/opioids/providers/prescribing/guideline", re.I),
        ),
    },
    "cdc_overdose_prevention": {
        "source_type": "cdc/overdose_prevention",
        "publisher": "CDC",
        "source_id": "cdc_overdose_prevention_manual",
        "default_title": "CDC Overdose Prevention clinical guidance materials",
        "default_document_identifier": "overdose_prevention_guidance",
        "allowed_url_hosts": ("www.cdc.gov",),
        "allowed_url_patterns": (
            re.compile(r"/overdose-prevention", re.I),
        ),
    },
    "samhsa_tip": {
        "source_type": "samhsa/tips",
        "publisher": "SAMHSA",
        "source_id": "samhsa_tip63_medications_opioid_use_disorder_manual",
        "default_title": "SAMHSA TIP 63: Medications for Opioid Use Disorder",
        "default_document_identifier": "tip_63_moud",
        "tip_identifier": "TIP 63",
        "publication_identifier": "PEP21-02-01-002",
        "allowed_url_hosts": ("store.samhsa.gov", "www.samhsa.gov"),
        "allowed_url_patterns": (
            re.compile(r"tip-63", re.I),
            re.compile(r"PEP21-02-01-002", re.I),
        ),
    },
}


@dataclass
class ManualIntakeReport:
    status: ManualIntakeStatus
    record: dict[str, Any] = field(default_factory=dict)
    duplicate_source_ids: list[str] = field(default_factory=list)
    changed_version: dict[str, Any] | None = None
    linked_existing_artifact: bool = False
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "record": self.record,
            "duplicate_source_ids": self.duplicate_source_ids,
            "changed_version": self.changed_version,
            "linked_existing_artifact": self.linked_existing_artifact,
            "errors": self.errors,
        }


def _detect_media_type(*, file_path: Path, payload: bytes) -> str:
    suffix = file_path.suffix.lower()
    guessed, _encoding = mimetypes.guess_type(file_path.name)
    if payload.startswith(b"%PDF"):
        return "application/pdf"
    if payload.lstrip().startswith(b"<") or b"<html" in payload[:512].lower():
        return "text/html"
    if guessed:
        return guessed.split(";")[0].strip().lower()
    if suffix == ".pdf":
        return "application/pdf"
    if suffix in {".html", ".htm"}:
        return "text/html"
    raise ValueError(f"manual_intake_unsupported_media_type:{suffix or 'unknown'}")


def _assert_supported_media_type(media_type: str) -> None:
    if media_type not in SUPPORTED_MEDIA_TYPES:
        raise ValueError(f"manual_intake_unsupported_media_type:{media_type}")


def _assert_approved_publisher(publisher: str) -> dict[str, Any]:
    profile = APPROVED_PUBLISHERS.get(str(publisher or "").strip().upper())
    if profile is None:
        raise ValueError(f"manual_intake_unapproved_publisher:{publisher}")
    return profile


def _assert_approved_source_type(source_type: str) -> dict[str, Any]:
    profile = APPROVED_SOURCE_TYPES.get(str(source_type or "").strip().lower())
    if profile is None:
        raise ValueError(f"manual_intake_unapproved_source_type:{source_type}")
    return profile


def _assert_source_url_allowed(*, source_url: str, type_profile: dict[str, Any], publisher_key: str) -> None:
    assert_https_official_url(source_url, publisher=publisher_key)
    host = (urlparse(source_url).hostname or "").lower()
    allowed_hosts = type_profile.get("allowed_url_hosts") or ()
    if host not in allowed_hosts:
        raise ValueError(f"manual_intake_url_host_not_allowed:{host}")
    patterns = type_profile.get("allowed_url_patterns") or ()
    if patterns and not any(pattern.search(source_url) for pattern in patterns):
        raise ValueError(f"manual_intake_url_pattern_not_allowed:{source_url}")


def _count_pdf_pages(payload: bytes) -> int | None:
    if not payload.startswith(b"%PDF"):
        return None
    count = payload.count(b"/Type /Page") + payload.count(b"/Type/Page")
    return count or None


def _extract_html_title(payload: bytes) -> str | None:
    try:
        text = payload.decode("utf-8", errors="replace")
    except Exception:
        return None
    match = re.search(r"<title[^>]*>([^<]+)</title>", text, re.I)
    return match.group(1).strip() if match else None


def _index_records_by_url(registry: dict[str, Any]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for record in registry.get("records") or []:
        url = str(record.get("official_source_url") or "").rstrip("/")
        if url:
            indexed[url] = record
    return indexed


def _find_record_by_hash(registry: dict[str, Any], content_hash: str) -> dict[str, Any] | None:
    for record in registry.get("records") or []:
        if str(record.get("content_hash") or "") == content_hash:
            return record
    return None


def _assert_no_conflicting_duplicate(
    *,
    existing: dict[str, Any],
    source_url: str,
    title: str,
    source_id: str,
) -> None:
    if str(existing.get("official_source_url") or "").rstrip("/") != source_url.rstrip("/"):
        raise ValueError(
            f"manual_intake_duplicate_hash_conflicting_url:{source_id}:{existing.get('source_id')}"
        )
    if str(existing.get("title") or "") != title:
        raise ValueError(
            f"manual_intake_duplicate_hash_conflicting_title:{source_id}:{existing.get('source_id')}"
        )


def build_manual_intake_entry(
    *,
    source_type: str,
    publisher: str,
    source_url: str,
    title: str | None = None,
    document_identifier: str | None = None,
    document_version: str | None = None,
    publication_date: str | None = None,
    recommendation_identifiers: list[str] | None = None,
    section_headings: list[str] | None = None,
    page_numbers: list[int] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the governed intake entry payload (schema) without storing artifacts."""
    publisher_profile = _assert_approved_publisher(publisher)
    type_profile = _assert_approved_source_type(source_type)
    if type_profile["publisher"] != publisher.upper():
        raise ValueError(f"manual_intake_publisher_source_type_mismatch:{publisher}:{source_type}")
    publisher_key = publisher_profile["publisher_key"]
    _assert_source_url_allowed(
        source_url=source_url,
        type_profile=type_profile,
        publisher_key=publisher_key,
    )
    return {
        "source_id": type_profile["source_id"],
        "source_type": type_profile["source_type"],
        "publisher_key": publisher_key,
        "publisher": publisher_profile["display_name"],
        "title": title or type_profile["default_title"],
        "official_source_url": source_url,
        "document_identifier": document_identifier or type_profile["default_document_identifier"],
        "document_version": document_version or publication_date or utc_now_iso()[:10],
        "publication_date": publication_date,
        "license_status": publisher_profile["license_status"],
        "public_domain_status": publisher_profile["public_domain_status"],
        "attribution_requirements": list(publisher_profile["attribution_requirements"]),
        "third_party_content_status": publisher_profile["third_party_content_status"],
        "license_metadata": {
            "license_status": publisher_profile["license_status"],
            "public_domain_status": publisher_profile["public_domain_status"],
            "attribution_requirements": list(publisher_profile["attribution_requirements"]),
            "third_party_content_status": publisher_profile["third_party_content_status"],
        },
        "import_method": "manual",
        "manual_intake_source_type": source_type,
        "recommendation_identifiers": list(recommendation_identifiers or []),
        "section_headings": list(section_headings or []),
        "page_numbers": list(page_numbers or []),
        "tip_identifier": type_profile.get("tip_identifier"),
        "publication_identifier": type_profile.get("publication_identifier"),
        "intake_metadata": dict(metadata or {}),
        "executable": False,
        "active": False,
    }


def import_substance_source_manual(
    *,
    file_path: Path,
    source_url: str,
    publisher: str,
    source_type: str,
    title: str | None = None,
    document_identifier: str | None = None,
    document_version: str | None = None,
    publication_date: str | None = None,
    expected_hash: str | None = None,
    recommendation_identifiers: list[str] | None = None,
    section_headings: list[str] | None = None,
    page_numbers: list[int] | None = None,
    metadata_path: Path | None = None,
    dry_run: bool = False,
    registry_path: Path | None = None,
    artifact_root: Path | None = None,
) -> ManualIntakeReport:
    report = ManualIntakeReport(status="dry_run" if dry_run else "imported")
    if not str(source_url or "").strip():
        raise ValueError("manual_intake_missing_source_url")
    if not file_path.exists():
        raise ValueError(f"manual_intake_missing_file:{file_path}")

    extra_metadata: dict[str, Any] = {}
    if metadata_path is not None:
        extra_metadata = json.loads(metadata_path.read_text(encoding="utf-8"))

    entry = build_manual_intake_entry(
        source_type=source_type,
        publisher=publisher,
        source_url=source_url,
        title=title or extra_metadata.get("title"),
        document_identifier=document_identifier or extra_metadata.get("document_identifier"),
        document_version=document_version or extra_metadata.get("document_version"),
        publication_date=publication_date or extra_metadata.get("publication_date"),
        recommendation_identifiers=recommendation_identifiers
        or extra_metadata.get("recommendation_identifiers"),
        section_headings=section_headings or extra_metadata.get("section_headings"),
        page_numbers=page_numbers or extra_metadata.get("page_numbers"),
        metadata=extra_metadata,
    )

    if entry.get("active") is True or extra_metadata.get("active") is True:
        raise ValueError("manual_intake_active_state_forbidden")
    if entry.get("executable") is True or extra_metadata.get("executable") is True:
        raise ValueError("manual_intake_executable_state_forbidden")

    payload = file_path.read_bytes()
    media_type = _detect_media_type(file_path=file_path, payload=payload)
    _assert_supported_media_type(media_type)
    _validate_payload_size(media_type=media_type, payload=payload, source_id=entry["source_id"])

    content_hash = content_hash_bytes(payload)
    if expected_hash and expected_hash.lower() != content_hash.lower():
        raise ValueError(f"manual_intake_hash_mismatch:{expected_hash}:{content_hash}")

    if media_type == "application/pdf":
        pdf_pages = _count_pdf_pages(payload)
        if pdf_pages and not entry.get("page_numbers"):
            entry["page_numbers"] = list(range(1, pdf_pages + 1))
        entry["pdf_page_count"] = pdf_pages
    elif media_type == "text/html" and not title:
        html_title = _extract_html_title(payload)
        if html_title:
            entry["title"] = html_title

    registry = load_registry(registry_path)
    existing_by_id = index_registry_records(registry)
    existing_by_hash = hash_index(registry)
    existing_by_url = _index_records_by_url(registry)
    source_id = entry["source_id"]
    root = artifact_root or DEFAULT_ARTIFACT_ROOT

    hash_match = _find_record_by_hash(registry, content_hash)
    if hash_match:
        _assert_no_conflicting_duplicate(
            existing=hash_match,
            source_url=source_url,
            title=entry["title"],
            source_id=source_id,
        )
        report.status = "duplicate"
        report.duplicate_source_ids = existing_by_hash.get(content_hash, [])
        report.linked_existing_artifact = True
        entry["content_hash"] = content_hash
        entry["media_type"] = media_type
        entry["local_artifact_path"] = hash_match.get("local_artifact_path")
        entry["imported_at"] = utc_now_iso()
        record = _build_registry_record(
            entry=entry,
            artifact=None,
            resolved_url=source_url,
        )
        record["content_hash"] = content_hash
        record["local_artifact_path"] = hash_match.get("local_artifact_path")
        record["full_content_stored"] = True
        record["import_method"] = "manual"
        record["imported_at"] = entry["imported_at"]
        record["linked_existing_artifact"] = True
        for field_name in (
            "recommendation_identifiers",
            "section_headings",
            "page_numbers",
            "pdf_page_count",
            "tip_identifier",
            "publication_identifier",
            "public_domain_status",
            "import_method",
            "manual_intake_source_type",
        ):
            if entry.get(field_name) is not None:
                record[field_name] = entry[field_name]
        report.record = record
        if dry_run:
            report.status = "dry_run"
            return report
        updated_records = [item for item in registry.get("records") or [] if item.get("source_id") != source_id]
        updated_records.append(record)
        registry["records"] = updated_records
        save_registry(registry, path=registry_path or DEFAULT_REGISTRY_PATH, dry_run=False)
        return report

    prior_url = existing_by_url.get(source_url.rstrip("/"))
    prior_id = existing_by_id.get(source_id)
    prior = prior_id or prior_url
    changed_version = False
    if prior and str(prior.get("content_hash") or "") != content_hash:
        changed_version = True
        entry["document_version"] = document_version or utc_now_iso()[:10]
        report.changed_version = {
            "source_id": source_id,
            "previous_hash": prior.get("content_hash"),
            "new_hash": content_hash,
            "previous_version": prior.get("document_version"),
            "new_version": entry["document_version"],
        }
        report.status = "changed_version"

    if dry_run:
        entry["content_hash"] = content_hash
        entry["media_type"] = media_type
        entry["imported_at"] = utc_now_iso()
        report.record = {
            **_build_registry_record(entry=entry, artifact=None, resolved_url=source_url),
            "content_hash": content_hash,
            "import_method": "manual",
            "imported_at": entry["imported_at"],
        }
        return report

    artifact = store_artifact(
        source_id=source_id,
        source_type=str(entry["source_type"]),
        official_source_url=source_url,
        publisher=str(entry["publisher"]),
        document_identifier=str(entry["document_identifier"]),
        document_version=str(entry["document_version"]),
        media_type=media_type,
        payload=payload,
        license_metadata=dict(entry.get("license_metadata") or {}),
        publication_date=entry.get("publication_date"),
        artifact_root=root,
    )

    record = _build_registry_record(entry=entry, artifact=artifact, resolved_url=source_url)
    record["import_method"] = "manual"
    record["imported_at"] = utc_now_iso()
    record["manual_intake_source_type"] = source_type
    record["executable"] = False
    for field_name in (
        "recommendation_identifiers",
        "section_headings",
        "page_numbers",
        "pdf_page_count",
        "tip_identifier",
        "publication_identifier",
        "public_domain_status",
    ):
        if entry.get(field_name) is not None:
            record[field_name] = entry[field_name]

    report.record = record
    updated_records = [item for item in registry.get("records") or [] if item.get("source_id") != source_id]
    updated_records.append(record)
    registry["records"] = updated_records
    registry["last_manual_intake_report"] = report.to_dict()
    save_registry(registry, path=registry_path or DEFAULT_REGISTRY_PATH, dry_run=False)
    return report
