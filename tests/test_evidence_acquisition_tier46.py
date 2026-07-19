"""Tier 4 / Tier 6 evidence acquisition — no scraping."""

from __future__ import annotations

import json
from pathlib import Path

import fitz

from backend.services.evidence.acquisition.manual_upload import (
    infer_from_filename,
    list_pending_uploads,
    process_pending_uploads,
    resolve_upload_meta,
)
from backend.services.evidence.acquisition.official_pdf import list_targets, load_catalog
from backend.services.evidence.acquisition.text_extract import extract_text
from backend.services.evidence.acquisition import get_source


def _make_tiny_pdf(path: Path, text: str = "OpenRx fixture guideline text.") -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def test_infer_from_filename():
    info = infer_from_filename("cardiology__acc__hf_guideline__2022.pdf")
    assert info["domain"] == "cardiology"
    assert info["organization_id"] == "acc"
    assert info["doc_id"] == "hf_guideline"
    assert info["version"] == "2022"
    assert info["rag_partition"] == "cardiology/acc"


def test_manual_upload_txt_fixture(tmp_path: Path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    src = uploads / "geriatrics__beers__sample_note__2023.txt"
    src.write_text(
        "AGS Beers Criteria sample text for Tier 6 intake testing.\n",
        encoding="utf-8",
    )
    sidecar = uploads / "geriatrics__beers__sample_note__2023.meta.json"
    sidecar.write_text(
        json.dumps(
            {
                "organization": "American Geriatrics Society",
                "title": "Beers sample note",
                "license_status": "operator_attested",
            }
        ),
        encoding="utf-8",
    )

    # Point document_store partition root at tmp
    import backend.services.evidence.acquisition.document_store as ds

    evidence_root = tmp_path / "evidence"
    evidence_root.mkdir()

    original_partition_dir = ds.partition_dir

    def _partition_dir(rag_partition: str) -> Path:
        parts = [p for p in rag_partition.strip("/").split("/") if p and p != ".."]
        return evidence_root.joinpath(*parts)

    ds.partition_dir = _partition_dir  # type: ignore[assignment]
    try:
        pending = list_pending_uploads(uploads)
        assert len(pending) == 1
        packages = process_pending_uploads(uploads_root=uploads, dry_run=False)
        assert len(packages) == 1
        package = packages[0]
        assert (package / "meta.json").exists()
        assert (package / "extracted.txt").exists()
        meta = json.loads((package / "meta.json").read_text(encoding="utf-8"))
        assert meta["acquisition"]["tier"] == 6
        assert meta["acquisition"]["method"] == "manual_upload"
        assert meta["license"]["status"] == "operator_attested"
        assert "Beers" in (package / "extracted.txt").read_text(encoding="utf-8")
        assert not src.exists()  # moved to processed/
        assert (uploads / "processed" / src.name).exists()
    finally:
        ds.partition_dir = original_partition_dir  # type: ignore[assignment]


def test_manual_upload_pdf_text_layer(tmp_path: Path):
    pdf = tmp_path / "pain__cdc_opioid__fixture__2022.pdf"
    _make_tiny_pdf(pdf, "CDC opioid fixture guideline.")
    job = resolve_upload_meta(pdf)
    assert job.rag_partition == "pain/cdc_opioid"
    assert job.doc_id == "fixture"
    text = extract_text(pdf)
    assert "opioid fixture" in text.text.lower()
    assert text.ocr_needed is False
    assert text.method == "pymupdf_text_layer"


def test_tier4_catalog_loads():
    catalog = load_catalog()
    assert catalog["version"] == 1
    targets = list_targets()
    ids = {t["id"] for t in targets}
    assert "cdc_opioid_mmwr_2022" in ids
    assert "uspstf_breast_cancer_bulletin_2024" in ids
    assert "choosing_wisely_five_questions" in ids
    beers = next(t for t in targets if t["id"] == "ags_beers")
    assert beers.get("skip") is True


def test_registry_manual_upload_active():
    src = get_source("manual_upload")
    assert src is not None
    assert src["status"] == "active"
    assert src["acquisition_tier"] == 6


def test_extract_text_marks_empty_pdf_ocr_needed(tmp_path: Path):
    pdf = tmp_path / "blank.pdf"
    doc = fitz.open()
    doc.new_page()
    doc.save(pdf)
    doc.close()
    result = extract_text(pdf)
    assert result.ocr_needed is True
    assert result.char_count < 40
