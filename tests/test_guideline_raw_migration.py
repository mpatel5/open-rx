"""Tests for governed Guidelines/ raw intake migration."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import fitz
import pytest

import backend.services.evidence.acquisition.guideline_ingest as guideline_ingest
import backend.services.evidence.acquisition.guideline_raw_migration as migration
from backend.services.evidence.acquisition.guideline_ingest import map_raw_pdf_to_evidence_package
from backend.services.evidence.acquisition.guideline_raw_migration import (
    build_ada_filename_index,
    evidence_package_path,
    execute_guidelines_raw_migration,
    fix_diabetes_domain_casing,
    ismp_governed_intake_path,
    plan_ada_migrations,
    plan_ags_migrations,
    plan_guidelines_raw_migration,
    plan_ismp_migrations,
    raw_intake_path,
    sha256_file,
)


def _make_pdf(path: Path, text: str = "guideline") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(path)
    doc.close()


@pytest.fixture
def migration_roots(tmp_path, monkeypatch):
    guidelines_root = tmp_path / "Guidelines"
    ismp_root = tmp_path / "ISMP"
    evidence_root = tmp_path / "data" / "evidence"
    snapshots_root = tmp_path / "data" / "knowledge_snapshots"
    reference_root = tmp_path / "data" / "reference"
    db_root = tmp_path / "data" / "db"
    manifest_path = tmp_path / "data" / "mappings" / "guidelines_raw_migration_manifest.json"
    for path in (guidelines_root, ismp_root, evidence_root, snapshots_root, reference_root, db_root):
        path.mkdir(parents=True)
    monkeypatch.setattr(migration, "GUIDELINES_ROOT", guidelines_root)
    monkeypatch.setattr(migration, "ISMP_ROOT", ismp_root)
    monkeypatch.setattr(migration, "EVIDENCE_ROOT", evidence_root)
    monkeypatch.setattr(migration, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(migration, "DEFAULT_MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(guideline_ingest, "GUIDELINES_ROOT", guidelines_root)
    monkeypatch.setattr(guideline_ingest, "ISMP_ROOT", ismp_root)
    monkeypatch.setattr(guideline_ingest, "EVIDENCE_ROOT", evidence_root)
    return {
        "guidelines": guidelines_root,
        "ismp": ismp_root,
        "evidence": evidence_root,
        "snapshots": snapshots_root,
        "reference": reference_root,
        "db": db_root,
        "manifest": manifest_path,
        "project": tmp_path,
    }


def _write_package(evidence_root: Path, domain: str, org: str, slug: str, source_name: str) -> Path:
    package = evidence_root / domain / org / slug
    package.mkdir(parents=True)
    pdf = package / "source.pdf"
    _make_pdf(pdf, f"{slug} text")
    meta = {
        "acquisition": {"source_filename": source_name},
        "document_slug": slug,
    }
    (package / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return package


def test_raw_to_processed_path_mirroring(migration_roots):
    raw_pdf = raw_intake_path("diabetes", "ada", "soc_2026_dc26s001_2026")
    _make_pdf(migration_roots["project"] / raw_pdf)
    mapped = map_raw_pdf_to_evidence_package(
        migration_roots["project"] / raw_pdf,
        evidence_root=migration_roots["evidence"],
    )
    assert mapped == migration_roots["evidence"] / "diabetes" / "ada" / "soc_2026_dc26s001_2026"


def test_canonical_slug_reuse_from_processed_package(migration_roots):
    _write_package(
        migration_roots["evidence"],
        "diabetes",
        "ada",
        "soc_2026_dc26s001_2026",
        "dc26s001.pdf",
    )
    legacy_pdf = migration_roots["guidelines"] / "Diabetes" / "dc26s001.pdf"
    _make_pdf(legacy_pdf, "ada section 1")
    entries = plan_ada_migrations()
    assert len(entries) == 1
    assert entries[0].canonical_document_slug == "soc_2026_dc26s001_2026"
    assert entries[0].destination_path == "Guidelines/diabetes/ada/soc_2026_dc26s001_2026/source.pdf"


def test_ada_multi_document_mapping(migration_roots):
    filenames = ("dc26s001.pdf", "dc26s002.pdf", "dca_soc_2026_suppl.pdf")
    slugs = (
        "soc_2026_dc26s001_2026",
        "soc_2026_dc26s002_2026",
        "soc_2026_dca_soc_2026_suppl_2026",
    )
    for filename, slug in zip(filenames, slugs, strict=True):
        _write_package(migration_roots["evidence"], "diabetes", "ada", slug, filename)
        _make_pdf(migration_roots["guidelines"] / "Diabetes" / filename, slug)
    entries = plan_ada_migrations()
    assert len(entries) == 3
    assert {entry.canonical_document_slug for entry in entries} == set(slugs)


def test_beers_criteria_planned_without_processed_package(migration_roots):
    beers_dir = migration_roots["guidelines"] / "Medication Safety" / "AGS" / "Beers_Criteria_2023"
    primary = beers_dir / "American Geriatrics Society 2023 updated AGS Beers Criteria.pdf"
    companion = beers_dir / "Alternative Treatments 2025.pdf"
    _make_pdf(primary, "beers 2023")
    _make_pdf(companion, "beers companion")
    entries = plan_ags_migrations()
    assert len(entries) == 2
    primary_entry = next(entry for entry in entries if entry.canonical_document_slug == "beers_criteria_2023")
    assert primary_entry.status == "planned"
    assert primary_entry.destination_path == "Guidelines/medication_safety/ags/beers_criteria_2023/source.pdf"
    companion_entry = next(
        entry for entry in entries if entry.canonical_document_slug == "beers_criteria_2023_alternative_treatments_2025"
    )
    assert companion_entry.status == "planned"


def test_beers_criteria_planned_when_processed_package_exists(migration_roots):
    package = _write_package(
        migration_roots["evidence"],
        "medication_safety",
        "ags",
        "beers_criteria_2023",
        "beers.pdf",
    )
    beers_dir = migration_roots["guidelines"] / "Medication Safety" / "AGS" / "Beers_Criteria_2023"
    primary = beers_dir / "American Geriatrics Society 2023 updated AGS Beers Criteria.pdf"
    _make_pdf(primary, "beers 2023")
    entries = plan_ags_migrations()
    assert len(entries) == 1
    assert entries[0].status == "planned"
    assert entries[0].evidence_package_path == str(package.relative_to(migration_roots["project"]))


def test_duplicate_destination_protection(migration_roots):
    _write_package(
        migration_roots["evidence"],
        "diabetes",
        "ada",
        "soc_2026_dc26s001_2026",
        "dc26s001.pdf",
    )
    _write_package(
        migration_roots["evidence"],
        "diabetes",
        "ada",
        "soc_2026_dc26s002_2026",
        "dc26s002.pdf",
    )
    _make_pdf(migration_roots["guidelines"] / "Diabetes" / "dc26s001.pdf")
    _make_pdf(migration_roots["guidelines"] / "Diabetes" / "dc26s002.pdf")
    index = build_ada_filename_index()
    index["dc26s002.pdf"] = index["dc26s001.pdf"]
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(migration, "build_ada_filename_index", lambda: index)
    with pytest.raises(ValueError, match="Multiple PDFs map to the same destination"):
        plan_ada_migrations()
    monkeypatch.undo()


def test_hash_preservation_on_execute(migration_roots):
    package = _write_package(
        migration_roots["evidence"],
        "diabetes",
        "ada",
        "soc_2026_dc26s001_2026",
        "dc26s001.pdf",
    )
    legacy_pdf = migration_roots["guidelines"] / "Diabetes" / "dc26s001.pdf"
    legacy_pdf.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(package / "source.pdf", legacy_pdf)
    before_hash = sha256_file(legacy_pdf)
    report = execute_guidelines_raw_migration(dry_run=False)
    migrated = next(entry for entry in report["entries"] if entry["status"] == "migrated")
    destination = migration_roots["project"] / migrated["destination_path"]
    assert sha256_file(destination) == before_hash == migrated["sha256"]
    assert sha256_file(package / "source.pdf") == before_hash
    assert not legacy_pdf.exists()


def test_execute_does_not_modify_processed_evidence_or_snapshots(migration_roots):
    package = _write_package(
        migration_roots["evidence"],
        "diabetes",
        "ada",
        "soc_2026_dc26s001_2026",
        "dc26s001.pdf",
    )
    snapshot_file = migration_roots["snapshots"] / "active.json"
    snapshot_file.write_text('{"snapshot_id":"snap_test"}', encoding="utf-8")
    reference_file = migration_roots["reference"] / "catalog.json"
    reference_file.write_text("{}", encoding="utf-8")
    db_file = migration_roots["db"] / "cache.sqlite"
    db_file.write_bytes(b"sqlite")
    evidence_before = {
        path: path.read_bytes()
        for path in package.rglob("*")
        if path.is_file()
    }
    protected_before = {
        snapshot_file: snapshot_file.read_bytes(),
        reference_file: reference_file.read_bytes(),
        db_file: db_file.read_bytes(),
    }
    _make_pdf(migration_roots["guidelines"] / "Diabetes" / "dc26s001.pdf")
    execute_guidelines_raw_migration(dry_run=False)
    evidence_after = {
        path: path.read_bytes()
        for path in package.rglob("*")
        if path.is_file()
    }
    assert evidence_before == evidence_after
    assert snapshot_file.read_bytes() == protected_before[snapshot_file]
    assert reference_file.read_bytes() == protected_before[reference_file]
    assert db_file.read_bytes() == protected_before[db_file]


def test_missing_processed_package_raises_for_ada(migration_roots):
    _make_pdf(migration_roots["guidelines"] / "Diabetes" / "dc26s001.pdf")
    with pytest.raises(ValueError, match="Missing processed-package mapping"):
        plan_ada_migrations()


def test_plan_guidelines_raw_migration_combines_sources(migration_roots):
    _write_package(
        migration_roots["evidence"],
        "diabetes",
        "ada",
        "soc_2026_dc26s001_2026",
        "dc26s001.pdf",
    )
    _make_pdf(migration_roots["guidelines"] / "Diabetes" / "dc26s001.pdf")
    beers_dir = migration_roots["guidelines"] / "Medication Safety" / "AGS" / "Beers_Criteria_2023"
    _make_pdf(beers_dir / "American Geriatrics Society 2023 updated AGS Beers Criteria.pdf")
    _make_pdf(migration_roots["ismp"] / "ISMP_ConfusedDrugNames.pdf")
    entries = plan_guidelines_raw_migration()
    assert len(entries) == 3
    assert sum(1 for entry in entries if entry.status == "planned") == 3


def test_ismp_governed_intake_path_mirroring(migration_roots):
    ismp_pdf = migration_roots["ismp"] / "Safety Sheet" / "6285443ea071552e53024eb4_Novolog-13.1.pdf"
    _make_pdf(ismp_pdf)
    destination = ismp_governed_intake_path(ismp_pdf)
    assert destination == (
        migration_roots["guidelines"]
        / "medication_safety"
        / "ismp"
        / "safety_sheet"
        / "6285443ea071552e53024eb4_novolog_13_1"
        / "source.pdf"
    )


def test_fix_diabetes_domain_casing(migration_roots):
    diabetes_dir = migration_roots["guidelines"] / "Diabetes"
    diabetes_dir.mkdir(parents=True)
    (diabetes_dir / "ada").mkdir()
    planned = fix_diabetes_domain_casing(dry_run=True)
    assert planned == "Guidelines/Diabetes -> Guidelines/diabetes"
    fix_diabetes_domain_casing(dry_run=False)
    diabetes_names = [
        child.name
        for child in migration_roots["guidelines"].iterdir()
        if child.is_dir() and child.name.lower() == "diabetes"
    ]
    assert diabetes_names == ["diabetes"]
