"""Tests for knowledge source PDF intake."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from backend.services.evidence.acquisition.guideline_ingest import IngestOutcome, IngestStatus
from backend.services.knowledge.source_intake import (
    SourceIntakeError,
    _validate_source_id,
    create_knowledge_source_from_pdf,
)

MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def test_validate_source_id_rejects_invalid():
    with pytest.raises(SourceIntakeError):
        _validate_source_id("Bad ID")
    with pytest.raises(SourceIntakeError):
        _validate_source_id("")


def test_validate_source_id_accepts_slug():
    assert _validate_source_id("my_guideline_2026") == "my_guideline_2026"


def test_create_rejects_non_pdf():
    with pytest.raises(SourceIntakeError, match="pdf_invalid"):
        create_knowledge_source_from_pdf(
            pdf_bytes=b"not a pdf",
            source_id="test_guideline_2026",
            title="Test Guideline",
            organization="Test Org",
            clinical_domain="infectious",
            reviewer_identity="reviewer@example.com",
        )


@patch("backend.services.knowledge.source_intake.get_knowledge_source_detail")
@patch("backend.services.knowledge.source_intake.sync_frontend_registry")
@patch("backend.services.knowledge.source_intake.save_registry")
@patch("backend.services.knowledge.source_intake.build_knowledge_source_registry")
@patch("backend.services.knowledge.source_intake.ingest_guideline_pdf")
def test_create_writes_pdf_and_registers_source(
    mock_ingest,
    mock_build_registry,
    mock_save_registry,
    mock_sync_frontend,
    mock_detail,
    tmp_path,
    monkeypatch,
):
    guidelines_root = tmp_path / "Guidelines"
    guidelines_root.mkdir()
    monkeypatch.setattr(
        "backend.services.knowledge.source_intake.GUIDELINES_ROOT",
        guidelines_root,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.source_intake._REPO_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.source_intake.load_registry",
        lambda refresh=False: {},
    )

    package_path = tmp_path / "data" / "evidence" / "infectious" / "idsa" / "test_guideline_2026"
    package_path.mkdir(parents=True)
    (package_path / "meta.json").write_text("{}\n", encoding="utf-8")

    mock_ingest.return_value = IngestOutcome(
        status=IngestStatus.CREATED,
        raw_path=guidelines_root / "infectious" / "idsa" / "test_guideline_2026" / "source.pdf",
        package_path=package_path,
        document_hash="abc123",
        message="created",
    )
    mock_build_registry.return_value = {}
    mock_detail.return_value = {"sourceId": "test_guideline_2026", "verificationStatus": "needs_review"}

    result = create_knowledge_source_from_pdf(
        pdf_bytes=MINIMAL_PDF,
        source_id="test_guideline_2026",
        title="Test Guideline",
        organization="IDSA",
        clinical_domain="infectious",
        original_source_url="https://example.org/guideline.pdf",
        reviewer_identity="reviewer@example.com",
    )

    raw_pdf = guidelines_root / "infectious" / "idsa" / "test_guideline_2026" / "source.pdf"
    assert raw_pdf.is_file()
    assert result["sourceId"] == "test_guideline_2026"
    mock_ingest.assert_called_once()
    mock_save_registry.assert_called_once()
    mock_sync_frontend.assert_called_once()
