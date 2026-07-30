"""Tier 6 — Manual upload intake under ``data/evidence/uploads/``.

Operators drop authorized PDFs/TXT (optional ``*.meta.json`` sidecar). This
module copies/normalizes into ``data/evidence/{domain}/{org}/`` with versioned
metadata. It does **not** scrape or bypass access controls.

Filename convention (when no sidecar / partial sidecar)::

    {domain}__{org}__{doc_id}__{version}.pdf
    e.g. cardiology__acc__hf_guideline__2022.pdf

CLI::

    python -m backend.services.evidence.acquisition.manual_upload
    python -m backend.services.evidence.acquisition.manual_upload --dry-run
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.services.evidence.acquisition.document_store import (
    UPLOADS_ROOT,
    build_meta,
    slugify,
    write_evidence_package,
)
from backend.services.evidence.acquisition.types import AcquisitionMethod

SUPPORTED_SUFFIXES = {".pdf", ".txt"}
SKIP_NAMES = {".gitkeep", "readme.md", "readme.txt"}
PROCESSED_DIRNAME = "processed"
FAILED_DIRNAME = "failed"


@dataclass
class UploadJob:
    source_path: Path
    sidecar_path: Path | None
    meta: dict[str, Any]
    doc_id: str
    rag_partition: str


def _is_intake_candidate(path: Path) -> bool:
    if not path.is_file():
        return False
    name = path.name.lower()
    if name in SKIP_NAMES or name.endswith(".meta.json"):
        return False
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        return False
    # Ignore files already under processed/ or failed/
    parts = {p.lower() for p in path.parts}
    if PROCESSED_DIRNAME in parts or FAILED_DIRNAME in parts:
        return False
    return True


def list_pending_uploads(uploads_root: Path | None = None) -> list[Path]:
    root = uploads_root or UPLOADS_ROOT
    if not root.exists():
        return []
    return sorted(p for p in root.rglob("*") if _is_intake_candidate(p))


def _sidecar_for(source: Path) -> Path | None:
    candidate = source.with_suffix(source.suffix + ".meta.json")
    if candidate.exists():
        return candidate
    alt = source.with_name(source.stem + ".meta.json")
    if alt.exists():
        return alt
    return None


def _load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Sidecar must be a JSON object: {path}")
    return data


def infer_from_filename(filename: str) -> dict[str, Any]:
    """Parse ``domain__org__doc_id__version.ext`` (version optional)."""
    stem = Path(filename).stem
    parts = [p for p in stem.split("__") if p]
    if len(parts) < 2:
        raise ValueError(
            f"Cannot infer partition from {filename!r}; use "
            "{domain}__{org}__{doc_id}[__{version}].ext or a .meta.json sidecar"
        )
    domain, org = parts[0], parts[1]
    doc_id = parts[2] if len(parts) >= 3 else stem
    version = parts[3] if len(parts) >= 4 else None
    title = doc_id.replace("_", " ").strip().title()
    return {
        "domain": domain,
        "organization_id": org,
        "organization": org.replace("_", " ").upper(),
        "doc_id": doc_id,
        "version": version,
        "title": title,
        "rag_partition": f"{domain}/{org}",
    }


def resolve_upload_meta(source: Path, sidecar: Path | None = None) -> UploadJob:
    sidecar = sidecar if sidecar is not None else _sidecar_for(source)
    sidecar_data: dict[str, Any] = _load_json(sidecar) if sidecar else {}
    inferred: dict[str, Any] = {}
    try:
        inferred = infer_from_filename(source.name)
    except ValueError:
        if not sidecar_data:
            raise

    domain = str(sidecar_data.get("domain") or inferred.get("domain") or "")
    org_id = str(
        sidecar_data.get("organization_id")
        or sidecar_data.get("org")
        or inferred.get("organization_id")
        or ""
    )
    rag_partition = str(
        sidecar_data.get("rag_partition")
        or (f"{domain}/{org_id}" if domain and org_id else "")
    )
    if not rag_partition or "/" not in rag_partition:
        raise ValueError(
            f"Missing rag_partition for {source.name}; provide sidecar or "
            "filename {domain}__{org}__{doc_id}.ext"
        )
    domain = domain or rag_partition.split("/", 1)[0]
    org_id = org_id or rag_partition.split("/", 1)[1]
    doc_id = slugify(
        str(sidecar_data.get("doc_id") or inferred.get("doc_id") or source.stem)
    )
    title = str(
        sidecar_data.get("title")
        or inferred.get("title")
        or doc_id.replace("_", " ").title()
    )
    version = sidecar_data.get("version", inferred.get("version"))
    if version is not None:
        version = str(version)
    organization = str(
        sidecar_data.get("organization") or inferred.get("organization") or org_id
    )
    license_obj = sidecar_data.get("license") if isinstance(sidecar_data.get("license"), dict) else {}
    license_status = str(
        sidecar_data.get("license_status")
        or license_obj.get("status")
        or "operator_attested"
    )
    license_notes = sidecar_data.get("license_notes") or license_obj.get("notes")
    source_url = sidecar_data.get("source_url")

    meta = build_meta(
        organization=organization,
        organization_id=org_id,
        domain=domain,
        title=title,
        version=version,
        rag_partition=rag_partition,
        acquisition_tier=6,
        acquisition_method=AcquisitionMethod.MANUAL_UPLOAD.value,
        license_status=license_status,
        license_notes=(
            str(license_notes)
            if license_notes
            else "Operator attested redistribution rights for this upload."
        ),
        source_url=str(source_url) if source_url else None,
        source_filename=source.name,
        extra={"upload_sidecar": sidecar.name if sidecar else None},
    )
    return UploadJob(
        source_path=source,
        sidecar_path=sidecar,
        meta=meta,
        doc_id=doc_id,
        rag_partition=rag_partition,
    )


def _move_to(subdir: str, *paths: Path | None, uploads_root: Path) -> None:
    dest_root = uploads_root / subdir
    dest_root.mkdir(parents=True, exist_ok=True)
    for path in paths:
        if path is None or not path.exists():
            continue
        target = dest_root / path.name
        if target.exists():
            target = dest_root / f"{path.stem}_{path.stat().st_mtime_ns}{path.suffix}"
        shutil.move(str(path), str(target))


def process_upload(
    source: Path,
    *,
    uploads_root: Path | None = None,
    dry_run: bool = False,
    keep_in_place: bool = False,
) -> Path | None:
    """Process one pending upload; return package path (or None on dry-run)."""
    root = uploads_root or UPLOADS_ROOT
    job = resolve_upload_meta(source)
    if dry_run:
        print(
            f"[dry-run] {source.name} → {job.rag_partition}/{job.doc_id} "
            f"(tier=6 method=manual_upload)"
        )
        return None
    package = write_evidence_package(
        job.source_path,
        job.rag_partition,
        job.doc_id,
        job.meta,
        copy_source=True,
    )
    if not keep_in_place:
        _move_to(PROCESSED_DIRNAME, job.source_path, job.sidecar_path, uploads_root=root)
    print(f"Acquired {source.name} → {package}")
    return package


def process_pending_uploads(
    *,
    uploads_root: Path | None = None,
    dry_run: bool = False,
    keep_in_place: bool = False,
) -> list[Path]:
    root = uploads_root or UPLOADS_ROOT
    root.mkdir(parents=True, exist_ok=True)
    results: list[Path] = []
    for path in list_pending_uploads(root):
        try:
            package = process_upload(
                path,
                uploads_root=root,
                dry_run=dry_run,
                keep_in_place=keep_in_place,
            )
            if package is not None:
                results.append(package)
        except Exception as exc:  # noqa: BLE001 — CLI batch: isolate per-file failures
            print(f"FAILED {path.name}: {exc}", file=sys.stderr)
            if not dry_run and not keep_in_place:
                _move_to(FAILED_DIRNAME, path, _sidecar_for(path), uploads_root=root)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Process Tier 6 manual evidence uploads under data/evidence/uploads/"
    )
    parser.add_argument(
        "--uploads-dir",
        type=Path,
        default=None,
        help="Override uploads root (default: data/evidence/uploads)",
    )
    parser.add_argument("--dry-run", action="store_true", help="List actions only")
    parser.add_argument(
        "--keep-in-place",
        action="store_true",
        help="Do not move sources into uploads/processed/",
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Process a single file instead of scanning pending uploads",
    )
    args = parser.parse_args(argv)
    root = args.uploads_dir or UPLOADS_ROOT
    if args.file:
        process_upload(
            args.file,
            uploads_root=root,
            dry_run=args.dry_run,
            keep_in_place=args.keep_in_place,
        )
        return 0
    pending = list_pending_uploads(root)
    if not pending:
        print(f"No pending uploads in {root}")
        return 0
    print(f"Found {len(pending)} pending upload(s) in {root}")
    process_pending_uploads(
        uploads_root=root,
        dry_run=args.dry_run,
        keep_in_place=args.keep_in_place,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
