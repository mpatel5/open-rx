"""Knowledge source intake — create governed sources from uploaded PDFs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from backend.models.knowledge_source import KnowledgeSource
from backend.services.evidence.acquisition.document_store import slugify
from backend.services.evidence.acquisition.guideline_ingest import (
    GUIDELINES_ROOT,
    IngestStatus,
    ingest_guideline_pdf,
)
from backend.services.evidence.knowledge_source_registry import (
    REGISTRY_PATH,
    _apply_canonical_corrections,
    build_knowledge_source_registry,
    load_registry,
    save_registry,
)
from backend.services.knowledge.source_verification import get_knowledge_source_detail

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FRONTEND_REGISTRY_PATH = _REPO_ROOT / "frontend" / "src" / "data" / "knowledgeSources.json"
_SOURCE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,79}$")
_DOMAIN_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")

CLINICAL_DOMAINS = (
    "cardiology",
    "critical_care",
    "dermatology",
    "diabetes",
    "emergency",
    "endocrinology",
    "gastroenterology",
    "geriatrics",
    "hematology",
    "hepatology",
    "infectious",
    "medication_safety",
    "nephrology",
    "neurology",
    "nutrition",
    "oncology",
    "ophthalmology",
    "orthopedics",
    "pain",
    "pediatrics",
    "pharmacogenomics",
    "preventive",
    "psychiatry",
    "pulmonary",
    "rheumatology",
    "transplant",
    "womens_health",
)


class SourceIntakeError(ValueError):
    """Raised when intake validation or ingestion fails."""


def sync_frontend_registry() -> Path:
    if not REGISTRY_PATH.exists():
        raise FileNotFoundError("knowledge_source_registry_missing")
    _FRONTEND_REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    _FRONTEND_REGISTRY_PATH.write_text(REGISTRY_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    return _FRONTEND_REGISTRY_PATH


def _validate_source_id(source_id: str) -> str:
    value = (source_id or "").strip().lower()
    if not _SOURCE_ID_RE.fullmatch(value):
        raise SourceIntakeError(
            "source_id_invalid: use lowercase letters, numbers, and underscores (2-80 chars)"
        )
    return value


def _validate_domain(clinical_domain: str) -> str:
    value = (clinical_domain or "").strip().lower()
    if not _DOMAIN_RE.fullmatch(value):
        raise SourceIntakeError("clinical_domain_invalid")
    if value not in CLINICAL_DOMAINS:
        raise SourceIntakeError(f"clinical_domain_unsupported:{value}")
    return value


def _write_sidecar(
    raw_dir: Path,
    *,
    title: str,
    organization: str,
    organization_slug: str,
    source_url: str | None,
    version: str | None,
    reviewer_identity: str,
) -> None:
    sidecar = {
        "title": title,
        "organization": organization,
        "organization_id": organization_slug,
        "source_url": source_url,
        "version": version,
        "acquisition_tier": 6,
        "acquisition_method": "km_pdf_upload",
        "license_status": "operator_attested",
        "license_notes": f"Uploaded via Knowledge Management by {reviewer_identity}",
    }
    (raw_dir / "ingest.sidecar.json").write_text(
        json.dumps(sidecar, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _upsert_registry_entry(
    *,
    source_id: str,
    title: str,
    organization: str,
    version: str | None,
    local_pdf: str,
    ingestion_meta_file: str,
    original_source_url: str | None,
    navigation_url: str | None,
) -> None:
    registry = build_knowledge_source_registry()
    _apply_canonical_corrections(registry)

    source = registry.get(source_id) or KnowledgeSource(sourceId=source_id)
    source.organization = organization
    source.guideline = title
    source.version = version or source.version or ""
    source.localPdf = local_pdf
    source.ingestionMetaFile = ingestion_meta_file
    source.status = "governed"
    if navigation_url:
        source.navigationUrl = navigation_url
    if original_source_url:
        source.originalSourceUrl = original_source_url
        source.sourceUrlMethod = "manual_entry"
    elif not source.originalSourceUrl:
        source.sourceUrlMethod = "missing"

    registry[source_id] = source
    save_registry(registry)
    sync_frontend_registry()
    load_registry(refresh=True)


def create_knowledge_source_from_pdf(
    *,
    pdf_bytes: bytes,
    source_id: str,
    title: str,
    organization: str,
    clinical_domain: str,
    organization_slug: str | None = None,
    version: str | None = None,
    original_source_url: str | None = None,
    navigation_url: str | None = None,
    reviewer_identity: str,
    force: bool = False,
) -> dict[str, Any]:
    if not pdf_bytes:
        raise SourceIntakeError("pdf_required")
    if not pdf_bytes.startswith(b"%PDF"):
        raise SourceIntakeError("pdf_invalid")

    source_id = _validate_source_id(source_id)
    clinical_domain = _validate_domain(clinical_domain)
    title = (title or "").strip()
    organization = (organization or "").strip()
    if not title:
        raise SourceIntakeError("title_required")
    if not organization:
        raise SourceIntakeError("organization_required")

    org_slug = slugify(organization_slug or organization)
    raw_dir = GUIDELINES_ROOT / clinical_domain / org_slug / source_id
    raw_pdf = raw_dir / "source.pdf"

    registry = load_registry(refresh=True)
    if source_id in registry and not force:
        existing = registry[source_id]
        if existing.localPdf and Path(_REPO_ROOT / existing.localPdf).exists():
            raise SourceIntakeError("source_id_exists")

    if raw_pdf.exists() and not force:
        raise SourceIntakeError("source_path_exists")

    raw_dir.mkdir(parents=True, exist_ok=True)
    _write_sidecar(
        raw_dir,
        title=title,
        organization=organization,
        organization_slug=org_slug,
        source_url=original_source_url,
        version=version,
        reviewer_identity=reviewer_identity,
    )
    raw_pdf.write_bytes(pdf_bytes)

    outcome = ingest_guideline_pdf(raw_pdf, force=force)
    if outcome.status == IngestStatus.FAILED:
        raise SourceIntakeError(outcome.message)
    if outcome.status == IngestStatus.CONFLICT and not force:
        raise SourceIntakeError(outcome.message)

    local_pdf = str(raw_pdf.relative_to(_REPO_ROOT))
    meta_file = ""
    if outcome.package_path:
        meta_candidate = outcome.package_path / "meta.json"
        if meta_candidate.exists():
            meta_file = str(meta_candidate.relative_to(_REPO_ROOT))

    _upsert_registry_entry(
        source_id=source_id,
        title=title,
        organization=organization,
        version=version,
        local_pdf=local_pdf,
        ingestion_meta_file=meta_file,
        original_source_url=(original_source_url or "").strip() or None,
        navigation_url=(navigation_url or "").strip() or None,
    )

    return get_knowledge_source_detail(source_id)
