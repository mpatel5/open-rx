"""Safe migration of raw guideline PDFs into the governed Guidelines/ intake layout."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from backend.paths import PROJECT_ROOT

GUIDELINES_ROOT = PROJECT_ROOT / "Guidelines"
EVIDENCE_ROOT = PROJECT_ROOT / "data" / "evidence"
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "data" / "mappings" / "guidelines_raw_migration_manifest.json"

MigrationStatus = Literal[
    "planned",
    "migrated",
    "skipped_no_processed_package",
    "skipped_ambiguous",
    "skipped_destination_conflict",
    "skipped_hash_mismatch",
    "failed",
]


@dataclass(frozen=True)
class MigrationEntry:
    original_path: str
    destination_path: str
    original_filename: str
    canonical_document_slug: str
    evidence_package_path: str
    sha256: str
    migration_timestamp: str | None
    status: MigrationStatus
    notes: str | None = None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def evidence_package_path(domain: str, organization: str, document_slug: str) -> Path:
    return EVIDENCE_ROOT / domain / organization / document_slug


def raw_intake_path(domain: str, organization: str, document_slug: str) -> Path:
    return GUIDELINES_ROOT / domain / organization / document_slug / "source.pdf"


def _load_package_meta(package_dir: Path) -> dict[str, Any]:
    for name in ("metadata.json", "meta.json"):
        path = package_dir / name
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"No metadata file in {package_dir}")


def build_ada_filename_index() -> dict[str, str]:
    """Map ADA source filenames to canonical package slugs from processed evidence."""
    index: dict[str, str] = {}
    ada_root = EVIDENCE_ROOT / "diabetes" / "ada"
    for package_dir in sorted(ada_root.glob("soc_2026_*")):
        if not package_dir.is_dir():
            continue
        meta = _load_package_meta(package_dir)
        source_filename = str((meta.get("acquisition") or {}).get("source_filename") or "")
        if not source_filename:
            raise ValueError(f"Missing source_filename in {package_dir}")
        if source_filename in index:
            raise ValueError(f"Ambiguous ADA mapping: {source_filename} maps to multiple packages")
        index[source_filename] = package_dir.name
    return index


def find_ags_processed_package(slug: str) -> Path | None:
    candidates = [
        EVIDENCE_ROOT / "medication_safety" / "ags" / slug,
        EVIDENCE_ROOT / "geriatrics" / "beers" / slug,
        EVIDENCE_ROOT / "geriatrics" / slug,
    ]
    for candidate in candidates:
        if candidate.is_dir() and (
            (candidate / "meta.json").exists()
            or (candidate / "metadata.json").exists()
            or (candidate / "extracted.txt").exists()
        ):
            return candidate
    return None


def plan_ada_migrations() -> list[MigrationEntry]:
    index = build_ada_filename_index()
    diabetes_dir = GUIDELINES_ROOT / "Diabetes"
    if not diabetes_dir.exists():
        return []

    entries: list[MigrationEntry] = []
    destination_seen: dict[str, str] = {}
    for pdf_path in sorted(diabetes_dir.glob("*.pdf")):
        source_filename = pdf_path.name
        package_slug = index.get(source_filename)
        if package_slug is None:
            raise ValueError(f"Missing processed-package mapping for ADA PDF {pdf_path}")
        evidence_path = evidence_package_path("diabetes", "ada", package_slug)
        destination = raw_intake_path("diabetes", "ada", package_slug)
        destination_key = str(destination)
        if destination_key in destination_seen:
            raise ValueError(
                f"Multiple PDFs map to the same destination: {destination_seen[destination_key]} and {pdf_path}"
            )
        destination_seen[destination_key] = str(pdf_path)
        if destination.exists():
            existing_hash = sha256_file(destination)
            new_hash = sha256_file(pdf_path)
            if existing_hash != new_hash:
                raise ValueError(f"Destination already contains a different PDF: {destination}")
        entries.append(
            MigrationEntry(
                original_path=str(pdf_path.relative_to(PROJECT_ROOT)),
                destination_path=str(destination.relative_to(PROJECT_ROOT)),
                original_filename=source_filename,
                canonical_document_slug=package_slug,
                evidence_package_path=str(evidence_path.relative_to(PROJECT_ROOT)),
                sha256=sha256_file(pdf_path),
                migration_timestamp=None,
                status="planned",
            )
        )
    return entries


def plan_ags_migrations() -> list[MigrationEntry]:
    beers_dir = GUIDELINES_ROOT / "Medication Safety" / "AGS" / "Beers_Criteria_2023"
    if not beers_dir.exists():
        return []

    entries: list[MigrationEntry] = []
    slug = "beers_criteria_2023"
    processed = find_ags_processed_package(slug)
    for pdf_path in sorted(beers_dir.glob("*.pdf")):
        is_primary_2023 = "2023 updated AGS Beers Criteria" in pdf_path.name
        if not is_primary_2023:
            entries.append(
                MigrationEntry(
                    original_path=str(pdf_path.relative_to(PROJECT_ROOT)),
                    destination_path="",
                    original_filename=pdf_path.name,
                    canonical_document_slug="",
                    evidence_package_path="",
                    sha256=sha256_file(pdf_path),
                    migration_timestamp=None,
                    status="skipped_ambiguous",
                    notes="Companion AGS PDF with no canonical processed-package mapping.",
                )
            )
            continue

        if processed is None:
            entries.append(
                MigrationEntry(
                    original_path=str(pdf_path.relative_to(PROJECT_ROOT)),
                    destination_path=str(
                        raw_intake_path("medication_safety", "ags", slug).relative_to(PROJECT_ROOT)
                    ),
                    original_filename=pdf_path.name,
                    canonical_document_slug=slug,
                    evidence_package_path="",
                    sha256=sha256_file(pdf_path),
                    migration_timestamp=None,
                    status="skipped_no_processed_package",
                    notes="No processed evidence package exists for beers_criteria_2023.",
                )
            )
            continue

        if processed.name != slug:
            entries.append(
                MigrationEntry(
                    original_path=str(pdf_path.relative_to(PROJECT_ROOT)),
                    destination_path="",
                    original_filename=pdf_path.name,
                    canonical_document_slug=slug,
                    evidence_package_path=str(processed.relative_to(PROJECT_ROOT)),
                    sha256=sha256_file(pdf_path),
                    migration_timestamp=None,
                    status="skipped_ambiguous",
                    notes=f"Processed package slug mismatch: expected {slug}, found {processed.name}",
                )
            )
            continue

        destination = raw_intake_path("medication_safety", "ags", slug)
        entries.append(
            MigrationEntry(
                original_path=str(pdf_path.relative_to(PROJECT_ROOT)),
                destination_path=str(destination.relative_to(PROJECT_ROOT)),
                original_filename=pdf_path.name,
                canonical_document_slug=slug,
                evidence_package_path=str(processed.relative_to(PROJECT_ROOT)),
                sha256=sha256_file(pdf_path),
                migration_timestamp=None,
                status="planned",
            )
        )
    return entries


def plan_guidelines_raw_migration() -> list[MigrationEntry]:
    return plan_ada_migrations() + plan_ags_migrations()


BLOCKING_STATUSES = frozenset(
    {
        "skipped_destination_conflict",
        "skipped_hash_mismatch",
        "failed",
    }
)


def unresolved_entries(entries: list[MigrationEntry]) -> list[MigrationEntry]:
    return [entry for entry in entries if entry.status not in {"planned", "migrated"}]


def blocking_entries(entries: list[MigrationEntry]) -> list[MigrationEntry]:
    return [entry for entry in entries if entry.status in BLOCKING_STATUSES]


def execute_guidelines_raw_migration(
    *,
    manifest_path: Path | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    manifest_path = manifest_path or DEFAULT_MANIFEST_PATH
    planned = plan_guidelines_raw_migration()
    if blocking_entries(planned) and not dry_run:
        raise ValueError(
            "Blocking migration mappings present; refusing to execute. "
            f"See dry-run report for {len(blocking_entries(planned))} blocking entries."
        )

    executed: list[MigrationEntry] = []
    for entry in planned:
        if entry.status != "planned":
            executed.append(entry)
            continue
        if dry_run:
            executed.append(entry)
            continue

        source = PROJECT_ROOT / entry.original_path
        destination = PROJECT_ROOT / entry.destination_path
        before_hash = sha256_file(source)
        if before_hash != entry.sha256:
            executed.append(
                replace(
                    entry,
                    status="skipped_hash_mismatch",
                    notes="Source hash changed since dry-run.",
                )
            )
            continue

        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            existing_hash = sha256_file(destination)
            if existing_hash != before_hash:
                executed.append(
                    replace(
                        entry,
                        status="skipped_destination_conflict",
                        notes="Destination already contains a different PDF.",
                    )
                )
                continue

        shutil.move(str(source), str(destination))
        after_hash = sha256_file(destination)
        if after_hash != before_hash:
            raise ValueError(f"Hash mismatch after move for {source}")

        evidence_pdf = PROJECT_ROOT / entry.evidence_package_path / "source.pdf"
        if evidence_pdf.exists() and sha256_file(evidence_pdf) != after_hash:
            executed.append(
                replace(
                    entry,
                    sha256=after_hash,
                    migration_timestamp=utc_now_iso(),
                    status="migrated",
                    notes="Raw PDF hash differs from existing processed source.pdf; raw intake only.",
                )
            )
        else:
            executed.append(
                replace(
                    entry,
                    sha256=after_hash,
                    migration_timestamp=utc_now_iso(),
                    status="migrated",
                    notes=None,
                )
            )

    report = {
        "generated_at": utc_now_iso(),
        "dry_run": dry_run,
        "entries": [entry.__dict__ for entry in executed],
        "summary": {
            "planned": sum(1 for entry in executed if entry.status == "planned"),
            "migrated": sum(1 for entry in executed if entry.status == "migrated"),
            "skipped": sum(1 for entry in executed if entry.status not in {"planned", "migrated"}),
        },
    }
    if not dry_run:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
