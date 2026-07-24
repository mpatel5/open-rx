"""Phase 1D scaffold tests for guideline ingestion entry point."""

import pytest

from backend.services.knowledge.guideline_snapshot_pipeline import build_guideline_source_snapshot
from backend.services.knowledge.ingestion.source_registry import get_registered_source


def test_clinical_guideline_source_is_registered():
    source = get_registered_source("clinical_guideline")
    assert source is not None
    assert source["provenance_contract"] == "guideline_document_identity_v1"


def test_guideline_snapshot_builder_is_not_catalog_seeded():
    with pytest.raises(NotImplementedError):
        build_guideline_source_snapshot()
