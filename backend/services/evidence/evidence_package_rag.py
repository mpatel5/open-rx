"""Index governed ``data/evidence/`` guideline packages into the RAG SQLite index."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.evidence.guidelines_chunker import chunk_all
from backend.services.evidence.guidelines_db import (
    delete_chunks_for_source_urls,
    init_guidelines_db,
    insert_chunks,
)
from backend.services.evidence.guidelines_embedder import embed_chunks

EVIDENCE_ROOT = PROJECT_ROOT / "data" / "evidence"
DEFAULT_INGEST_REPORT = (
    PROJECT_ROOT / "data" / "mappings" / "guideline_downloads_intake_ingest_report.json"
)

DOMAIN_CATEGORY = {
    "cardiology": "Cardiology",
    "critical_care": "Critical Care",
    "diabetes": "Endocrinology",
    "emergency_medicine": "Emergency Medicine",
    "endocrinology": "Endocrinology",
    "hepatology": "Hepatology",
    "infectious": "Infectious Disease",
    "medication_safety": "Medication Safety",
    "nephrology": "Nephrology",
    "neurology": "Neurology",
    "orthopedics": "Orthopedics",
    "pain": "Pain",
    "preventive": "Preventive",
    "pulmonary": "Pulmonology",
    "womens_health": "Women's Health",
}


def evidence_source_url(package_path: Path | str) -> str:
    rel = Path(package_path)
    if rel.is_absolute():
        rel = rel.relative_to(PROJECT_ROOT)
    return f"evidence://{rel.as_posix()}"


def guideline_id_for_package(metadata: dict[str, Any]) -> str:
    org = metadata.get("organization_id") or metadata.get("organization", "")
    slug = metadata.get("document_slug") or ""
    org_key = str(org).lower().replace(" ", "_")
    if org_key and slug:
        return f"{org_key}_{slug}"
    return slug or org_key or "guideline"


def load_package_metadata(package_dir: Path) -> dict[str, Any]:
    for name in ("metadata.json", "meta.json"):
        path = package_dir / name
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"No metadata.json in {package_dir}")


def package_to_rag_source(package_dir: Path) -> dict[str, Any] | None:
    """Build a crawler-compatible source dict from a governed evidence package."""
    package_dir = package_dir.resolve()
    if not package_dir.is_dir():
        return None

    extracted_path = package_dir / "extracted.txt"
    if not extracted_path.exists():
        return None

    metadata = load_package_metadata(package_dir)
    rel_package = package_dir.relative_to(PROJECT_ROOT)
    domain = metadata.get("clinical_domain") or metadata.get("domain") or rel_package.parts[1]
    title = metadata.get("title") or metadata.get("document_slug", "").replace("_", " ").title()
    source_url = metadata.get("source_url")
    if source_url and not str(source_url).startswith("evidence://"):
        canonical_url = evidence_source_url(rel_package)
    else:
        canonical_url = evidence_source_url(rel_package)

    return {
        "url": canonical_url,
        "title": title,
        "category": DOMAIN_CATEGORY.get(str(domain).lower(), str(domain).replace("_", " ").title()),
        "guideline_id": guideline_id_for_package(metadata),
        "raw_text": extracted_path.read_text(encoding="utf-8"),
        "evidence_package_path": rel_package.as_posix(),
        "document_hash": metadata.get("document_hash"),
        "publication_year": metadata.get("publication_year"),
        "organization_id": metadata.get("organization_id"),
    }


def discover_evidence_packages(
  evidence_root: Path | None = None,
  *,
  package_paths: list[Path] | None = None,
) -> list[Path]:
    root = evidence_root or EVIDENCE_ROOT
    if package_paths:
        return [Path(p).resolve() for p in package_paths]
    packages: list[Path] = []
    for metadata_path in sorted(root.rglob("metadata.json")):
        packages.append(metadata_path.parent)
    return packages


def load_ingest_report_packages(report_path: Path | None = None) -> list[Path]:
    path = report_path or DEFAULT_INGEST_REPORT
    report = json.loads(path.read_text(encoding="utf-8"))
    return [
        (PROJECT_ROOT / entry["evidence_package_path"]).resolve()
        for entry in report.get("entries", [])
        if entry.get("evidence_package_path")
    ]


def index_evidence_packages(
    package_dirs: list[Path],
    *,
    replace_existing: bool = True,
) -> dict[str, Any]:
    """Chunk, embed, and insert governed evidence packages into the guidelines index."""
    init_guidelines_db()
    indexed: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    total_chunks = 0

    for package_dir in package_dirs:
        source = package_to_rag_source(package_dir)
        if source is None:
            skipped.append({
                "package": str(package_dir.relative_to(PROJECT_ROOT)),
                "reason": "missing extracted.txt or metadata",
            })
            continue

        if replace_existing:
            delete_chunks_for_source_urls([source["url"]])

        chunks = chunk_all([source])
        embedded = embed_chunks(chunks) if chunks else []
        if embedded:
            insert_chunks(embedded)
            total_chunks += len(embedded)

        indexed.append({
            "evidence_package_path": source["evidence_package_path"],
            "guideline_id": source["guideline_id"],
            "source_url": source["url"],
            "title": source["title"],
            "chunks_indexed": len(embedded),
        })
        print(
            f"Indexed {source['evidence_package_path']} "
            f"({len(embedded)} chunks, guideline_id={source['guideline_id']})",
            flush=True,
        )

    return {
        "packages_requested": len(package_dirs),
        "packages_indexed": len(indexed),
        "packages_skipped": len(skipped),
        "chunks_indexed": total_chunks,
        "skipped": skipped,
        "indexed": indexed,
    }
