"""Tests for governed manual intake of substance-related official sources."""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

from backend.services.knowledge.sources.artifact_store import content_hash_bytes
from backend.services.knowledge.sources.substance_related_risk.manual_intake import (
    build_manual_intake_entry,
    import_substance_source_manual,
)
from backend.services.knowledge.sources.substance_related_risk.registry import load_registry
from backend.services.knowledge.sources.substance_related_risk.validation import registry_record_complete
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.reports.substance_related_risk_report import build_governed_substance_related_risk_report

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_ROOT = _REPO_ROOT / "tests" / "fixtures" / "substance_related_risk" / "manual"

CDC_URL = "https://www.cdc.gov/overdose-prevention/hcp/clinical-guidance/index.html"
SAMHSA_URL = (
    "https://store.samhsa.gov/product/tip-63-medications-opioid-use-disorder/PEP21-02-01-002"
)


@pytest.fixture
def cdc_pdf(tmp_path: Path) -> Path:
    return _FIXTURE_ROOT / "cdc_opioid_guideline_fixture.pdf"


@pytest.fixture
def samhsa_pdf(tmp_path: Path) -> Path:
    return _FIXTURE_ROOT / "samhsa_tip63_fixture.pdf"


def test_cdc_manual_pdf_intake(tmp_path: Path, cdc_pdf: Path):
    registry_path = tmp_path / "registry.json"
    artifact_root = tmp_path / "artifacts"
    report = import_substance_source_manual(
        file_path=cdc_pdf,
        source_url=CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        publication_date="2022-11-04",
        recommendation_identifiers=["cdc_naloxone_consideration"],
        section_headings=["Concurrent opioid and benzodiazepine use"],
        registry_path=registry_path,
        artifact_root=artifact_root,
    )
    assert report.status == "imported"
    record = report.record
    assert record["clinical_domain"] == "substance_related_risk"
    assert record["review_status"] == "needs_review"
    assert record["active"] is False
    assert record["import_method"] == "manual"
    assert record["media_type"] == "application/pdf"
    assert record["recommendation_identifiers"] == ["cdc_naloxone_consideration"]
    assert len(record["page_numbers"]) >= 2
    assert record.get("pdf_page_count", 0) >= 2
    assert not registry_record_complete(record)
    assert (artifact_root / "cdc/opioid_guideline").exists() or record["local_artifact_path"]


def test_samhsa_manual_pdf_intake(tmp_path: Path, samhsa_pdf: Path):
    registry_path = tmp_path / "registry.json"
    report = import_substance_source_manual(
        file_path=samhsa_pdf,
        source_url=SAMHSA_URL,
        publisher="SAMHSA",
        source_type="samhsa_tip",
        publication_date="2021-01-01",
        registry_path=registry_path,
        artifact_root=tmp_path / "artifacts",
    )
    assert report.status == "imported"
    record = report.record
    assert record["tip_identifier"] == "TIP 63"
    assert record["publication_identifier"] == "PEP21-02-01-002"
    assert record["executable"] is False
    assert record["third_party_content_status"] == "review_required_for_embedded_materials"


def test_official_domain_validation_rejects_non_official_url(cdc_pdf: Path):
    with pytest.raises(ValueError, match="manual_intake_url_host_not_allowed|substance_source_official_domain_mismatch"):
        build_manual_intake_entry(
            source_type="cdc_guideline",
            publisher="CDC",
            source_url="https://example.test/guideline.html",
        )


def test_hash_generation_matches_file(cdc_pdf: Path):
    expected = content_hash_bytes(cdc_pdf.read_bytes())
    entry = build_manual_intake_entry(
        source_type="cdc_guideline",
        publisher="CDC",
        source_url=CDC_URL,
    )
    report = import_substance_source_manual(
        file_path=cdc_pdf,
        source_url=CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        expected_hash=expected,
        dry_run=True,
    )
    assert report.record["content_hash"] == expected


def test_hash_mismatch_rejected(cdc_pdf: Path):
    with pytest.raises(ValueError, match="manual_intake_hash_mismatch"):
        import_substance_source_manual(
            file_path=cdc_pdf,
            source_url=CDC_URL,
            publisher="CDC",
            source_type="cdc_guideline",
            expected_hash="0" * 64,
            dry_run=True,
        )


def test_duplicate_detection_links_existing_artifact(tmp_path: Path, cdc_pdf: Path):
    registry_path = tmp_path / "registry.json"
    artifact_root = tmp_path / "artifacts"
    first = import_substance_source_manual(
        file_path=cdc_pdf,
        source_url=CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        registry_path=registry_path,
        artifact_root=artifact_root,
    )
    second = import_substance_source_manual(
        file_path=cdc_pdf,
        source_url=CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        registry_path=registry_path,
        artifact_root=artifact_root,
    )
    assert second.status == "duplicate"
    assert second.linked_existing_artifact is True
    assert second.record["local_artifact_path"] == first.record["local_artifact_path"]
    registry = load_registry(registry_path)
    assert len(registry["records"]) == 1


def test_changed_version_detection(tmp_path: Path, cdc_pdf: Path, samhsa_pdf: Path):
    registry_path = tmp_path / "registry.json"
    artifact_root = tmp_path / "artifacts"
    import_substance_source_manual(
        file_path=cdc_pdf,
        source_url=CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        document_version="2022-11-04",
        registry_path=registry_path,
        artifact_root=artifact_root,
    )
    changed = import_substance_source_manual(
        file_path=samhsa_pdf,
        source_url=CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        document_version="2026-08-11",
        title="CDC Clinical Practice Guideline for Prescribing Opioids for Pain",
        registry_path=registry_path,
        artifact_root=artifact_root,
    )
    assert changed.status == "changed_version"
    assert changed.changed_version is not None
    registry = load_registry(registry_path)
    assert len(registry["records"]) == 1
    assert registry["records"][0]["document_version"] == "2026-08-11"


def test_non_official_publisher_rejected(cdc_pdf: Path):
    with pytest.raises(ValueError, match="manual_intake_unapproved_publisher"):
        import_substance_source_manual(
            file_path=cdc_pdf,
            source_url=CDC_URL,
            publisher="ACME",
            source_type="cdc_guideline",
            dry_run=True,
        )


def test_active_state_blocked_via_metadata(tmp_path: Path, cdc_pdf: Path):
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps({"active": True}))
    with pytest.raises(ValueError, match="manual_intake_active_state_forbidden"):
        import_substance_source_manual(
            file_path=cdc_pdf,
            source_url=CDC_URL,
            publisher="CDC",
            source_type="cdc_guideline",
            metadata_path=metadata,
            dry_run=True,
        )


def test_executable_pathway_blocked_via_metadata(tmp_path: Path, samhsa_pdf: Path):
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps({"executable": True}))
    with pytest.raises(ValueError, match="manual_intake_executable_state_forbidden"):
        import_substance_source_manual(
            file_path=samhsa_pdf,
            source_url=SAMHSA_URL,
            publisher="SAMHSA",
            source_type="samhsa_tip",
            metadata_path=metadata,
            dry_run=True,
        )


def test_source_metadata_completeness(tmp_path: Path, cdc_pdf: Path):
    report = import_substance_source_manual(
        file_path=cdc_pdf,
        source_url=CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        publication_date="2022-11-04",
        dry_run=True,
    )
    record = report.record
    for field in (
        "source_id",
        "source_type",
        "publisher",
        "title",
        "official_source_url",
        "document_identifier",
        "document_version",
        "content_hash",
        "media_type",
        "license_status",
        "review_status",
        "clinical_domain",
        "import_method",
        "imported_at",
    ):
        assert record.get(field), field


def test_no_runtime_retrieval_added_to_evaluation_or_reports():
    eval_source = inspect.getsource(evaluate_substance_related_risk_criteria)
    report_source = inspect.getsource(build_governed_substance_related_risk_report)
    assert "import_substance_source_manual" not in eval_source
    assert "import_substance_source_manual" not in report_source


def test_active_snapshot_is_guideline_taps_combined():
    active = json.loads((_REPO_ROOT / "data/knowledge_snapshots/active.json").read_text())
    assert active.get("active_snapshot_id") == "snap_2026_08_guideline_taps_combined_v1"
    assert active.get("active_policy_snapshot_id") == "clinical_policy_v1"
