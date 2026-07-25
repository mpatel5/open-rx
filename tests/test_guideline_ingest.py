"""Tests for raw guideline / ISMP PDF ingestion into governed evidence packages."""

from __future__ import annotations

import json
from pathlib import Path

import fitz
import pytest

import backend.services.evidence.acquisition.guideline_ingest as guideline_ingest
from backend.services.evidence.acquisition.guideline_ingest import (
    IngestStatus,
    ingest_guideline_pdf,
    map_raw_pdf_to_evidence_package,
    sha256_file,
)
from backend.services.knowledge.ingestion.guideline_document import load_governed_guideline_document
from backend.services.knowledge.snapshot import active_knowledge_snapshot, deactivate_knowledge_snapshot


def _make_pdf(path: Path, text: str) -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def _make_blank_pdf(path: Path) -> None:
    doc = fitz.open()
    doc.new_page()
    doc.save(path)
    doc.close()


@pytest.fixture
def ingest_roots(tmp_path, monkeypatch):
    guidelines_root = tmp_path / "Guidelines"
    ismp_root = tmp_path / "ISMP"
    evidence_root = tmp_path / "data" / "evidence"
    guidelines_root.mkdir(parents=True)
    ismp_root.mkdir(parents=True)
    evidence_root.mkdir(parents=True)
    monkeypatch.setattr(guideline_ingest, "GUIDELINES_ROOT", guidelines_root)
    monkeypatch.setattr(guideline_ingest, "ISMP_ROOT", ismp_root)
    monkeypatch.setattr(guideline_ingest, "EVIDENCE_ROOT", evidence_root)
    monkeypatch.setattr(guideline_ingest, "PROJECT_ROOT", tmp_path)
    return {
        "guidelines": guidelines_root,
        "ismp": ismp_root,
        "evidence": evidence_root,
        "project": tmp_path,
    }


def test_path_mapping_guidelines(ingest_roots):
    raw_pdf = (
        ingest_roots["guidelines"]
        / "cardiology"
        / "acc_aha"
        / "af_2023_acc_aha_accp_hrs"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    _make_pdf(raw_pdf, "AF guideline text")
    package = map_raw_pdf_to_evidence_package(raw_pdf)
    assert package == ingest_roots["evidence"] / "cardiology" / "acc_aha" / "af_2023_acc_aha_accp_hrs"


def test_path_mapping_ismp_nested(ingest_roots):
    raw_pdf = ingest_roots["ismp"] / "Safety Sheet" / "warfarin.pdf"
    raw_pdf.parent.mkdir(parents=True)
    _make_pdf(raw_pdf, "ISMP warfarin safety sheet")
    package = map_raw_pdf_to_evidence_package(raw_pdf)
    assert package == ingest_roots["evidence"] / "medication_safety" / "ismp" / "safety_sheet" / "warfarin"


def test_hash_calculation(ingest_roots):
    raw_pdf = (
        ingest_roots["guidelines"]
        / "cardiology"
        / "acc_aha"
        / "af_2023_acc_aha_accp_hrs"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    _make_pdf(raw_pdf, "hash fixture")
    first = sha256_file(raw_pdf)
    second = sha256_file(raw_pdf)
    assert first == second
    assert len(first) == 64


def test_ingest_creates_governed_package(ingest_roots):
    raw_pdf = (
        ingest_roots["guidelines"]
        / "cardiology"
        / "acc_aha"
        / "af_2023_acc_aha_accp_hrs"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    sidecar = raw_pdf.parent / "ingest.sidecar.json"
    sidecar.write_text(
        json.dumps(
            {
                "title": "2023 AF Guideline",
                "source_url": "https://example.org/af",
                "route_id": "atrial_fibrillation",
                "license_file": "Licenses/example.pdf",
            }
        ),
        encoding="utf-8",
    )
    _make_pdf(
        raw_pdf,
        "## 6.1.2 Bleeding Risk\nPatients with AF should be evaluated for bleeding risk.",
    )
    outcome = ingest_guideline_pdf(raw_pdf)
    assert outcome.status is IngestStatus.CREATED
    package = outcome.package_path
    assert package is not None
    for name in (
        "source.pdf",
        "extracted.txt",
        "metadata.json",
        "sections.json",
        "document_hash.txt",
        "extraction_report.json",
        "meta.json",
    ):
        assert (package / name).exists()

    metadata = json.loads((package / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["clinical_domain"] == "cardiology"
    assert metadata["organization_id"] == "acc_aha"
    assert metadata["document_slug"] == "af_2023_acc_aha_accp_hrs"
    assert metadata["route_id"] == "atrial_fibrillation"
    assert metadata["document_hash"] == outcome.document_hash

    sections = json.loads((package / "sections.json").read_text(encoding="utf-8"))
    assert sections["sectionCount"] >= 1
    assert any(item["sectionKey"] == "6_1_2_bleeding_risk" for item in sections["sections"])

    report = json.loads((package / "extraction_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "completed"
    assert report["pageCount"] == 1


def test_duplicate_detection_skips_unchanged(ingest_roots):
    raw_pdf = (
        ingest_roots["guidelines"]
        / "cardiology"
        / "acc_aha"
        / "af_2023_acc_aha_accp_hrs"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    _make_pdf(raw_pdf, "duplicate fixture")
    first = ingest_guideline_pdf(raw_pdf)
    second = ingest_guideline_pdf(raw_pdf)
    assert first.status is IngestStatus.CREATED
    assert second.status is IngestStatus.UNCHANGED


def test_existing_destination_protection_on_hash_change(ingest_roots):
    raw_pdf = (
        ingest_roots["guidelines"]
        / "cardiology"
        / "acc_aha"
        / "af_2023_acc_aha_accp_hrs"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    _make_pdf(raw_pdf, "version one")
    assert ingest_guideline_pdf(raw_pdf).status is IngestStatus.CREATED
    _make_pdf(raw_pdf, "version two")
    conflict = ingest_guideline_pdf(raw_pdf)
    assert conflict.status is IngestStatus.CONFLICT
    extracted = (conflict.package_path / "extracted.txt").read_text(encoding="utf-8")
    assert "version one" in extracted


def test_annual_version_preservation_as_sibling_packages(ingest_roots):
    base = ingest_roots["guidelines"] / "diabetes" / "ada"
    pdf_2026 = base / "soc_2026" / "source.pdf"
    pdf_2027 = base / "soc_2027" / "source.pdf"
    pdf_2026.parent.mkdir(parents=True)
    pdf_2027.parent.mkdir(parents=True)
    _make_pdf(pdf_2026, "ADA SOC 2026")
    _make_pdf(pdf_2027, "ADA SOC 2027")
    outcome_2026 = ingest_guideline_pdf(pdf_2026)
    outcome_2027 = ingest_guideline_pdf(pdf_2027)
    assert outcome_2026.status is IngestStatus.CREATED
    assert outcome_2027.status is IngestStatus.CREATED
    assert outcome_2026.package_path != outcome_2027.package_path
    assert (ingest_roots["evidence"] / "diabetes" / "ada" / "soc_2026").exists()
    assert (ingest_roots["evidence"] / "diabetes" / "ada" / "soc_2027").exists()


def test_metadata_generation_fields(ingest_roots):
    raw_pdf = (
        ingest_roots["guidelines"]
        / "preventive"
        / "uspstf"
        / "breast_cancer_screening_2024"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    _make_pdf(raw_pdf, "USPSTF bulletin")
    outcome = ingest_guideline_pdf(raw_pdf)
    metadata = outcome.metadata
    assert metadata is not None
    assert metadata["publication_year"] == "2024"
    assert metadata["parser_version"]
    assert metadata["original_raw_path"].startswith("Guidelines/")
    assert metadata["governed_package_path"].startswith("data/evidence/")


def test_scanned_page_warnings(ingest_roots):
    raw_pdf = ingest_roots["ismp"] / "blank_sheet.pdf"
    _make_blank_pdf(raw_pdf)
    outcome = ingest_guideline_pdf(raw_pdf)
    assert outcome.status is IngestStatus.CREATED
    report = json.loads((outcome.package_path / "extraction_report.json").read_text(encoding="utf-8"))
    assert report["suspectedScannedPages"] == [1]
    assert "ocr_needed" in report["warnings"]


def test_malformed_pdf_handling(ingest_roots):
    raw_pdf = (
        ingest_roots["guidelines"]
        / "cardiology"
        / "acc_aha"
        / "broken"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    raw_pdf.write_bytes(b"not-a-real-pdf")
    outcome = ingest_guideline_pdf(raw_pdf)
    assert outcome.status is IngestStatus.FAILED
    assert "Malformed" in outcome.message or "unreadable" in outcome.message.lower()


def test_no_snapshot_activation_during_ingestion(ingest_roots, monkeypatch):
    deactivate_knowledge_snapshot()
    active_knowledge_snapshot.cache_clear()
    raw_pdf = (
        ingest_roots["guidelines"]
        / "cardiology"
        / "acc_aha"
        / "af_2023_acc_aha_accp_hrs"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    _make_pdf(raw_pdf, "no snapshot activation")
    outcome = ingest_guideline_pdf(raw_pdf)
    assert outcome.status is IngestStatus.CREATED
    assert active_knowledge_snapshot() is None


def test_governed_loader_reads_new_package_format(ingest_roots):
    raw_pdf = (
        ingest_roots["guidelines"]
        / "cardiology"
        / "acc_aha"
        / "af_2023_acc_aha_accp_hrs"
        / "source.pdf"
    )
    raw_pdf.parent.mkdir(parents=True)
    _make_pdf(raw_pdf, "## 4.2.1 Oral Anticoagulation\nClass I recommendation text.")
    package = ingest_guideline_pdf(raw_pdf).package_path
    document = load_governed_guideline_document(corpus_path=package)
    assert "4_2_1_oral_anticoagulation" in document.section_text
    assert document.document_hash
