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
from backend.services.evidence.acquisition.document_store import slugify

GUIDELINES_ROOT = PROJECT_ROOT / "Guidelines"
ISMP_ROOT = PROJECT_ROOT / "ISMP"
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


def ismp_governed_intake_path(ismp_pdf: Path) -> Path:
    """Map a legacy ``ISMP/`` PDF to governed ``Guidelines/medication_safety/ismp/...`` intake."""
    relative = ismp_pdf.relative_to(ISMP_ROOT.resolve())
    parent_parts = list(relative.parent.parts) if relative.parent != Path(".") else []
    slug_parts = [slugify(part) for part in parent_parts if part not in {".", ""}]
    slug_parts.append(slugify(relative.stem))
    return GUIDELINES_ROOT.joinpath("medication_safety", "ismp", *slug_parts, "source.pdf")


def diabetes_domain_needs_casing_fix() -> bool:
    for child in GUIDELINES_ROOT.iterdir():
        if child.is_dir() and child.name.lower() == "diabetes" and child.name != "diabetes":
            return True
    return False


def fix_diabetes_domain_casing(*, dry_run: bool = True) -> str | None:
    """Rename ``Guidelines/Diabetes/`` to ``Guidelines/diabetes/`` on case-insensitive filesystems."""
    if not diabetes_domain_needs_casing_fix():
        return None
    src = next(
        child
        for child in GUIDELINES_ROOT.iterdir()
        if child.is_dir() and child.name.lower() == "diabetes"
    )
    dst = GUIDELINES_ROOT / "diabetes"
    tmp = GUIDELINES_ROOT / "_diabetes_domain_rename_tmp"
    if dry_run:
        return f"{src.relative_to(PROJECT_ROOT)} -> {dst.relative_to(PROJECT_ROOT)}"
    if tmp.exists():
        raise ValueError(f"Temporary rename path already exists: {tmp}")
    src.rename(tmp)
    tmp.rename(dst)
    return f"{src.relative_to(PROJECT_ROOT)} -> {dst.relative_to(PROJECT_ROOT)}"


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


def _diabetes_legacy_dir() -> Path | None:
    """Return legacy ADA PDF folder, matching Diabetes or diabetes after casing fix."""
    if not GUIDELINES_ROOT.exists():
        return None
    for child in GUIDELINES_ROOT.iterdir():
        if child.is_dir() and child.name.lower() == "diabetes":
            return child
    return None


def plan_ada_migrations() -> list[MigrationEntry]:
    index = build_ada_filename_index()
    diabetes_dir = _diabetes_legacy_dir()
    if diabetes_dir is None:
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
    slug_by_filename: list[tuple[str, str]] = [
        ("2023 updated AGS Beers Criteria", "beers_criteria_2023"),
        ("Alternative Treatments", "beers_criteria_2023_alternative_treatments_2025"),
    ]
    for pdf_path in sorted(beers_dir.glob("*.pdf")):
        slug = next((slug for needle, slug in slug_by_filename if needle in pdf_path.name), None)
        if slug is None:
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
                    notes="Unrecognized AGS Beers PDF filename.",
                )
            )
            continue

        processed = find_ags_processed_package(slug)
        if processed is not None and processed.name != slug:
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
        evidence_path = (
            str(processed.relative_to(PROJECT_ROOT))
            if processed is not None
            else str(evidence_package_path("medication_safety", "ags", slug).relative_to(PROJECT_ROOT))
        )
        notes = None
        if processed is None:
            notes = "No processed evidence package yet; migrating raw intake only."
        entries.append(
            MigrationEntry(
                original_path=str(pdf_path.relative_to(PROJECT_ROOT)),
                destination_path=str(destination.relative_to(PROJECT_ROOT)),
                original_filename=pdf_path.name,
                canonical_document_slug=slug,
                evidence_package_path=evidence_path,
                sha256=sha256_file(pdf_path),
                migration_timestamp=None,
                status="planned",
                notes=notes,
            )
        )
    return entries


def plan_ismp_migrations() -> list[MigrationEntry]:
    if not ISMP_ROOT.exists():
        return []

    entries: list[MigrationEntry] = []
    destination_seen: dict[str, str] = {}
    for pdf_path in sorted(ISMP_ROOT.rglob("*.pdf")):
        destination = ismp_governed_intake_path(pdf_path)
        destination_key = str(destination)
        if destination_key in destination_seen:
            raise ValueError(
                f"Multiple ISMP PDFs map to the same destination: {destination_seen[destination_key]} and {pdf_path}"
            )
        destination_seen[destination_key] = str(pdf_path)
        if destination.exists():
            existing_hash = sha256_file(destination)
            new_hash = sha256_file(pdf_path)
            if existing_hash != new_hash:
                raise ValueError(f"Destination already contains a different PDF: {destination}")

        relative_parts = destination.relative_to(GUIDELINES_ROOT).parts
        document_slug = "/".join(relative_parts[2:-1])  # medication_safety/ismp/<slug>/source.pdf
        entries.append(
            MigrationEntry(
                original_path=str(pdf_path.relative_to(PROJECT_ROOT)),
                destination_path=str(destination.relative_to(PROJECT_ROOT)),
                original_filename=pdf_path.name,
                canonical_document_slug=document_slug,
                evidence_package_path=str(
                    (EVIDENCE_ROOT / "medication_safety" / "ismp" / document_slug).relative_to(PROJECT_ROOT)
                ),
                sha256=sha256_file(pdf_path),
                migration_timestamp=None,
                status="planned",
                notes="Legacy ISMP/ intake migration.",
            )
        )
    return entries


def plan_guidelines_raw_migration() -> list[MigrationEntry]:
    return plan_ada_migrations() + plan_ags_migrations() + plan_ismp_migrations()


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
    domain_casing_fix = fix_diabetes_domain_casing(dry_run=dry_run)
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
        "domain_casing_fix": domain_casing_fix,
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
