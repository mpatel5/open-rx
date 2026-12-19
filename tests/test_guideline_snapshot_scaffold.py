import pytest
"""Phase 1D scaffold tests for guideline ingestion entry point."""

from backend.services.knowledge.guideline_snapshot_pipeline import build_guideline_source_snapshot
from backend.services.knowledge.ingestion.source_registry import get_registered_source
from tests.phase1d_guideline_fixtures import SNAPSHOT_ID, VALIDATION_RECORD_ID, af_corpus_path


def test_clinical_guideline_source_is_registered():
    source = get_registered_source("clinical_guideline")
    assert source is not None
    assert source["provenance_contract"] == "guideline_document_identity_v1"
    assert "guideline_gap" in source["allowed_criterion_types"]


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_guideline_snapshot_builder_is_source_extracted_not_catalog_seeded(tmp_path):
    output = build_guideline_source_snapshot(
        corpus_path=af_corpus_path(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D AF oral anticoagulation source-extracted slice",
        validation_record_id=VALIDATION_RECORD_ID,
        output_root=tmp_path / SNAPSHOT_ID,
    )
    manifest = (output / "manifest.json").read_text()
    assert "guideline_optimizer_rules.json" not in manifest
    assert (output / "criteria").exists()
