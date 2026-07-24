"""Phase 1D scaffold — governed clinical guideline document identity."""

from __future__ import annotations

from dataclasses import dataclass

from backend.services.knowledge.ingestion.source_registry import assert_source_registered


@dataclass
class GovernedGuidelineDocument:
    source_id: str
    document_id: str
    title: str
    version: str
    published_date: str | None
    retrieved_at: str
    document_hash: str
    section_text: dict[str, str]


def assert_guideline_source_registered() -> dict:
    """Ensure clinical guideline source is registered before ingestion work proceeds."""
    return assert_source_registered("clinical_guideline")
