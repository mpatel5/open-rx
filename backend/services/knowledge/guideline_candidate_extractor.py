"""Extract recommendation candidates from governed guideline sections (Phase 3.1b)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.services.knowledge.ingestion.guideline_document import (
    GovernedGuidelineDocument,
    load_governed_guideline_document,
)
from backend.services.knowledge.ingestion.guideline_extractor import (
    ExtractedGuidelineCandidate,
    extract_guideline_candidates_from_document,
)
from backend.services.knowledge.ingestion.versions import GUIDELINE_INGESTION_PIPELINE_VERSION


def extract_recommendation_candidates_from_document(
    document: GovernedGuidelineDocument,
    *,
    section_keys: tuple[str, ...] | None = None,
) -> list[ExtractedGuidelineCandidate]:
    """
    Extract class-tagged recommendation sentences from ``sections.json``-backed
    section text (or parsed headings when sections.json is absent).
    """
    return extract_guideline_candidates_from_document(document, section_keys=section_keys)


def extract_recommendation_candidates_from_corpus(
    *,
    corpus_path: Path,
    section_keys: tuple[str, ...] | None = None,
    document_loader=load_governed_guideline_document,
) -> tuple[GovernedGuidelineDocument, list[ExtractedGuidelineCandidate]]:
    document = document_loader(corpus_path=corpus_path)
    candidates = extract_recommendation_candidates_from_document(
        document,
        section_keys=section_keys,
    )
    return document, candidates


def extraction_method_metadata() -> dict[str, Any]:
    return {
        "pipelineVersion": GUIDELINE_INGESTION_PIPELINE_VERSION,
        "source": "sections.json",
    }
