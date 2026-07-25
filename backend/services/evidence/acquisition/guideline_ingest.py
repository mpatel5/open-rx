"""Ingest raw guideline or ISMP PDFs into governed ``data/evidence/`` packages."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.evidence.acquisition.document_store import slugify, utc_now_iso
from backend.services.evidence.acquisition.text_extract import DetailedTextExtractionResult, extract_pdf_detailed
from backend.services.knowledge.ingestion.guideline_sections import build_sections_json, parse_guideline_sections
from backend.services.knowledge.ingestion.versions import (
    GUIDELINE_INGESTION_PIPELINE_VERSION,
    GUIDELINE_SECTION_PARSER_VERSION,
)

GUIDELINES_ROOT = PROJECT_ROOT / "Guidelines"
ISMP_ROOT = PROJECT_ROOT / "ISMP"
LICENSES_ROOT = PROJECT_ROOT / "Licenses"
EVIDENCE_ROOT = PROJECT_ROOT / "data" / "evidence"

SIDECAR_NAMES = ("ingest.sidecar.json", "metadata.sidecar.json")


class IngestStatus(str, Enum):
    CREATED = "created"
    UNCHANGED = "unchanged"
    CONFLICT = "conflict"
    FAILED = "failed"


@dataclass(frozen=True)
class IngestOutcome:
    status: IngestStatus
    raw_path: Path
    package_path: Path | None
    document_hash: str | None
    message: str
    metadata: dict[str, Any] | None = None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def resolve_raw_pdf_path(raw_pdf: Path | str) -> Path:
    path = Path(raw_pdf)
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"Raw source PDF not found: {path}")
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"Expected a PDF file, got: {path}")
    return path


def map_raw_pdf_to_evidence_package(
    raw_pdf: Path | str,
    *,
    evidence_root: Path | None = None,
) -> Path:
    """Map a raw PDF under ``Guidelines/`` or ``ISMP/`` to a governed evidence package path."""
    raw_pdf = resolve_raw_pdf_path(raw_pdf)
    root = evidence_root or EVIDENCE_ROOT
    guidelines_root = GUIDELINES_ROOT.resolve()
    ismp_root = ISMP_ROOT.resolve()

    if _is_relative_to(raw_pdf, guidelines_root):
        relative_parent = raw_pdf.relative_to(guidelines_root).parent
        if str(relative_parent) in {"", "."}:
            raise ValueError(
                "Guideline PDFs must live under Guidelines/<domain>/<organization>/<document_slug>/source.pdf"
            )
        return root / relative_parent

    if _is_relative_to(raw_pdf, ismp_root):
        relative = raw_pdf.relative_to(ismp_root)
        parent_parts = list(relative.parent.parts) if relative.parent != Path(".") else []
        slug_parts = [slugify(part) for part in parent_parts if part not in {".", ""}]
        slug_parts.append(slugify(relative.stem))
        return root.joinpath("medication_safety", "ismp", *slug_parts)

    raise ValueError(
        f"Raw PDF must be under {guidelines_root} or {ismp_root}, got {raw_pdf}"
    )


def infer_path_metadata(package_rel: Path, *, source_kind: str) -> dict[str, Any]:
    parts = list(package_rel.parts)
    if source_kind == "ismp":
        domain = "medication_safety"
        organization_id = "ismp"
        document_slug = parts[-1] if parts else "document"
        title = document_slug.replace("_", " ").title()
        version = None
        publication_year = None
    else:
        if len(parts) < 3:
            raise ValueError(
                f"Guideline package path must be <domain>/<organization>/<document_slug>, got {package_rel}"
            )
        domain = parts[0]
        organization_id = parts[1]
        document_slug = parts[2]
        title = document_slug.replace("_", " ").title()
        year_match = re.search(r"(20\d{2})", document_slug)
        publication_year = year_match.group(1) if year_match else None
        version = publication_year
    return {
        "clinical_domain": domain,
        "organization_id": organization_id,
        "organization": organization_id.replace("_", " ").upper(),
        "document_slug": document_slug,
        "title": title,
        "publication_year": publication_year,
        "version": version,
        "source_kind": source_kind,
    }


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _load_sidecar(raw_pdf: Path) -> dict[str, Any]:
    for name in SIDECAR_NAMES:
        sidecar = raw_pdf.parent / name
        if sidecar.exists():
            return json.loads(sidecar.read_text(encoding="utf-8"))
    return {}


def _read_existing_hash(package_path: Path) -> str | None:
    hash_path = package_path / "document_hash.txt"
    if hash_path.exists():
        return hash_path.read_text(encoding="utf-8").strip()
    metadata_path = package_path / "metadata.json"
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        return str(metadata.get("document_hash") or "") or None
    legacy_meta = package_path / "meta.json"
    if legacy_meta.exists():
        metadata = json.loads(legacy_meta.read_text(encoding="utf-8"))
        return str(metadata.get("document_hash") or metadata.get("sha256") or "") or None
    return None


def _package_is_populated(package_path: Path) -> bool:
    return any(
        (package_path / name).exists()
        for name in ("metadata.json", "meta.json", "extracted.txt", "source.pdf")
    )


def build_metadata(
    *,
    raw_pdf: Path,
    package_path: Path,
    document_hash: str,
    extracted_text_hash: str,
    extraction: DetailedTextExtractionResult,
    sidecar: dict[str, Any],
    source_kind: str,
    evidence_root: Path | None = None,
) -> dict[str, Any]:
    root = evidence_root or EVIDENCE_ROOT
    package_rel = package_path.relative_to(root)
    inferred = infer_path_metadata(package_rel, source_kind=source_kind)
    acquired_at = utc_now_iso()
    license_file = sidecar.get("license_file")
    license_path = None
    if license_file:
        candidate = (PROJECT_ROOT / str(license_file)).resolve()
        if candidate.exists():
            license_path = str(candidate.relative_to(PROJECT_ROOT))

    metadata: dict[str, Any] = {
        "organization": sidecar.get("organization") or inferred["organization"],
        "organization_id": sidecar.get("organization_id") or inferred["organization_id"],
        "clinical_domain": sidecar.get("clinical_domain") or inferred["clinical_domain"],
        "domain": sidecar.get("clinical_domain") or inferred["clinical_domain"],
        "document_slug": inferred["document_slug"],
        "title": sidecar.get("title") or inferred["title"],
        "publication_year": sidecar.get("publication_year") or inferred["publication_year"],
        "version": sidecar.get("version") or inferred["version"],
        "source_kind": source_kind,
        "source_url": sidecar.get("source_url"),
        "retrieved_at": sidecar.get("retrieved_at") or acquired_at,
        "document_hash": document_hash,
        "extracted_text_hash": extracted_text_hash,
        "parser_version": GUIDELINE_SECTION_PARSER_VERSION,
        "ingestion_pipeline_version": GUIDELINE_INGESTION_PIPELINE_VERSION,
        "original_raw_path": str(raw_pdf.relative_to(PROJECT_ROOT)),
        "governed_package_path": str(package_path.relative_to(PROJECT_ROOT)),
        "license": {
            "status": sidecar.get("license_status") or sidecar.get("license", {}).get("status") or "source_specific",
            "notes": sidecar.get("license_notes") or sidecar.get("license", {}).get("notes"),
            "file": license_path,
        },
        "acquisition": {
            "tier": sidecar.get("acquisition_tier", 6),
            "method": sidecar.get("acquisition_method", "manual_guideline_ingest"),
            "acquired_at": acquired_at,
            "source_url": sidecar.get("source_url"),
            "source_filename": raw_pdf.name,
        },
        "text_extraction": {
            "method": extraction.method,
            "page_count": extraction.page_count,
            "char_count": extraction.char_count,
            "ocr_needed": extraction.ocr_needed,
            "notes": extraction.notes,
            "extracted_path": "extracted.txt",
        },
        "files": {
            "source": "source.pdf",
            "extracted": "extracted.txt",
            "metadata": "metadata.json",
            "sections": "sections.json",
            "document_hash": "document_hash.txt",
            "extraction_report": "extraction_report.json",
        },
        "rag_partition": "/".join(package_rel.parts[:2]) if len(package_rel.parts) >= 2 else str(package_rel),
    }
    for optional_key in (
        "guideline_id",
        "catalog_id",
        "connector_id",
        "route_id",
        "topic_id",
        "published_date",
    ):
        if sidecar.get(optional_key) is not None:
            metadata[optional_key] = sidecar[optional_key]
    return metadata


def build_extraction_report(
    *,
    extraction: DetailedTextExtractionResult,
    sections_payload: dict[str, Any],
    status: str,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    report_warnings = list(warnings or [])
    report_warnings.extend(extraction.warnings)
    return {
        "status": status,
        "extractionMethod": extraction.method,
        "pageCount": extraction.page_count,
        "charCount": extraction.char_count,
        "warnings": report_warnings,
        "lowTextPages": extraction.low_text_pages,
        "suspectedScannedPages": extraction.scanned_pages,
        "detectedTables": extraction.detected_tables,
        "sectionCount": sections_payload.get("sectionCount", 0),
        "completedAt": utc_now_iso(),
    }


def ingest_guideline_pdf(
    raw_pdf: Path | str,
    *,
    evidence_root: Path | None = None,
    force: bool = False,
) -> IngestOutcome:
    """
    Ingest a raw PDF from ``Guidelines/`` or ``ISMP/`` into ``data/evidence/``.

    Does not generate knowledge snapshots or activate clinical criteria.
    """
    root = evidence_root or EVIDENCE_ROOT
    raw_path = resolve_raw_pdf_path(raw_pdf)
    package_path = map_raw_pdf_to_evidence_package(raw_path, evidence_root=root)
    source_kind = "ismp" if "medication_safety" in package_path.parts else "guideline"
    document_hash = sha256_file(raw_path)

    if package_path.exists() and _package_is_populated(package_path):
        existing_hash = _read_existing_hash(package_path)
        if existing_hash == document_hash:
            return IngestOutcome(
                status=IngestStatus.UNCHANGED,
                raw_path=raw_path,
                package_path=package_path,
                document_hash=document_hash,
                message="Document hash unchanged; skipped processing.",
            )
        if not force:
            return IngestOutcome(
                status=IngestStatus.CONFLICT,
                raw_path=raw_path,
                package_path=package_path,
                document_hash=document_hash,
                message=(
                    "Destination package exists with a different document hash. "
                    "Create a new versioned document slug instead of replacing the prior source."
                ),
            )

    if package_path.exists() and not force:
        return IngestOutcome(
            status=IngestStatus.CONFLICT,
            raw_path=raw_path,
            package_path=package_path,
            document_hash=document_hash,
            message="Destination package exists; refusing to overwrite without --force.",
        )

    try:
        extraction = extract_pdf_detailed(raw_path)
    except ValueError as exc:
        return IngestOutcome(
            status=IngestStatus.FAILED,
            raw_path=raw_path,
            package_path=package_path,
            document_hash=document_hash,
            message=str(exc),
        )

    extracted_text = extraction.text + ("\n" if extraction.text else "")
    extracted_text_hash = sha256_text(extracted_text)
    sidecar = _load_sidecar(raw_path)
    section_text, section_hierarchy = parse_guideline_sections(extracted_text)
    sections_payload = build_sections_json(
        extracted_text,
        section_text=section_text,
        section_hierarchy=section_hierarchy,
    )
    metadata = build_metadata(
        raw_pdf=raw_path,
        package_path=package_path,
        document_hash=document_hash,
        extracted_text_hash=extracted_text_hash,
        extraction=extraction,
        sidecar=sidecar,
        source_kind=source_kind,
        evidence_root=root,
    )
    extraction_report = build_extraction_report(
        extraction=extraction,
        sections_payload=sections_payload,
        status="completed",
    )

    package_path.mkdir(parents=True, exist_ok=True)
    shutil.copy2(raw_path, package_path / "source.pdf")
    (package_path / "extracted.txt").write_text(extracted_text, encoding="utf-8")
    (package_path / "document_hash.txt").write_text(document_hash + "\n", encoding="utf-8")
    (package_path / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (package_path / "meta.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (package_path / "sections.json").write_text(
        json.dumps(sections_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (package_path / "extraction_report.json").write_text(
        json.dumps(extraction_report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    return IngestOutcome(
        status=IngestStatus.CREATED,
        raw_path=raw_path,
        package_path=package_path,
        document_hash=document_hash,
        message="Governed evidence package created.",
        metadata=metadata,
    )
