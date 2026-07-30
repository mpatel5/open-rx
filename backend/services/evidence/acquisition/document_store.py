"""Write versioned evidence packages under ``data/evidence/{partition}/``.

Each package is a directory::

    {doc_id}_{version}/
      source.pdf | source.txt
      extracted.txt
      meta.json

PDFs are typically gitignored; metadata + extracted text are kept in-repo.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.evidence.acquisition.text_extract import extract_text

EVIDENCE_ROOT = PROJECT_ROOT / "data" / "evidence"
UPLOADS_ROOT = EVIDENCE_ROOT / "uploads"
ACQUISITION_LOG = EVIDENCE_ROOT / "ACQUISITION_LOG.md"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(value: str, *, max_len: int = 80) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", (value or "").strip().lower()).strip("_")
    return (text or "document")[:max_len]


def partition_dir(rag_partition: str) -> Path:
    parts = [p for p in rag_partition.strip("/").split("/") if p and p != ".."]
    if len(parts) < 2:
        raise ValueError(
            f"rag_partition must be '{{domain}}/{{org}}', got {rag_partition!r}"
        )
    return EVIDENCE_ROOT.joinpath(*parts)


def package_dir(rag_partition: str, doc_id: str, version: str | None) -> Path:
    name = slugify(doc_id)
    if version:
        name = f"{name}_{slugify(str(version), max_len=32)}"
    return partition_dir(rag_partition) / name


def build_meta(
    *,
    organization: str,
    organization_id: str | None,
    domain: str,
    title: str,
    version: str | None,
    rag_partition: str,
    acquisition_tier: int,
    acquisition_method: str,
    license_status: str,
    license_notes: str | None = None,
    source_url: str | None = None,
    source_filename: str | None = None,
    text_extraction: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "organization": organization,
        "organization_id": organization_id,
        "domain": domain,
        "title": title,
        "version": version,
        "rag_partition": rag_partition,
        "acquisition": {
            "tier": acquisition_tier,
            "method": acquisition_method,
            "acquired_at": utc_now_iso(),
            "source_url": source_url,
            "source_filename": source_filename,
        },
        "license": {
            "status": license_status,
            "notes": license_notes,
        },
        "text_extraction": text_extraction or {},
        "parser": "backend.services.evidence.acquisition",
    }
    if extra:
        meta.update(extra)
    return meta


def write_evidence_package(
    source_path: Path,
    rag_partition: str,
    doc_id: str,
    meta: dict[str, Any],
    *,
    copy_source: bool = True,
) -> Path:
    """Normalize ``source_path`` into a partition package; return package directory."""
    version = meta.get("version")
    dest = package_dir(rag_partition, doc_id, version if isinstance(version, str) else None)
    dest.mkdir(parents=True, exist_ok=True)

    suffix = source_path.suffix.lower() or ".bin"
    source_dest = dest / f"source{suffix}"
    if copy_source:
        shutil.copy2(source_path, source_dest)
    else:
        shutil.move(str(source_path), str(source_dest))

    extraction = extract_text(source_dest)
    extracted_path = dest / "extracted.txt"
    extracted_path.write_text(extraction.text + ("\n" if extraction.text else ""), encoding="utf-8")

    meta = dict(meta)
    meta["text_extraction"] = {
        "method": extraction.method,
        "page_count": extraction.page_count,
        "char_count": extraction.char_count,
        "ocr_needed": extraction.ocr_needed,
        "notes": extraction.notes,
        "extracted_path": "extracted.txt",
    }
    meta["files"] = {
        "source": source_dest.name,
        "extracted": "extracted.txt",
        "meta": "meta.json",
    }
    meta_path = dest / "meta.json"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dest


def append_acquisition_log(lines: list[str]) -> None:
    """Append dated entries to ``data/evidence/ACQUISITION_LOG.md``."""
    ACQUISITION_LOG.parent.mkdir(parents=True, exist_ok=True)
    stamp = utc_now_iso()
    block = [f"## {stamp}", *lines, ""]
    if not ACQUISITION_LOG.exists():
        header = (
            "# Evidence acquisition log\n\n"
            "Authorized acquisition attempts only. 403 / paywall / HTML-portal "
            "targets are recorded and **not** retried with scrapers.\n\n"
        )
        ACQUISITION_LOG.write_text(header + "\n".join(block) + "\n", encoding="utf-8")
    else:
        with ACQUISITION_LOG.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(block) + "\n")
