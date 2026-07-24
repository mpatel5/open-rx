"""Phase 1D scaffold — guideline source-extracted snapshot orchestration."""

from __future__ import annotations

from backend.services.knowledge.ingestion.guideline_document import assert_guideline_source_registered


def build_guideline_source_snapshot(**_kwargs):
    """
    Placeholder for Phase 1D guideline ingestion.

  Does not read deprescribing, geriatric, or optimizer JSON catalogs.
    """
    assert_guideline_source_registered()
    raise NotImplementedError("Guideline source-extracted ingestion is not implemented yet.")
