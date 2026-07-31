"""Governed clinical guideline → StructuredCriterion ingestion orchestration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.services.knowledge.ingestion.guideline_candidate_builder import (
    guideline_candidate_to_structured_criterion,
    guideline_pair_candidate_to_structured_criterion,
)
from backend.services.knowledge.ingestion.guideline_document import (
    GovernedGuidelineDocument,
    load_governed_guideline_document,
)
from backend.services.knowledge.ingestion.guideline_extractor import extract_guideline_candidates_from_document
from backend.services.knowledge.ingestion.guideline_pair_extractor import (
    extract_guideline_pair_candidates_from_document,
)
from backend.services.knowledge.ingestion.guideline_section_selector import require_guideline_section
from backend.services.knowledge.ingestion.validation import validate_source_fidelity


def ingest_guideline_document_candidates(
    *,
    corpus_path: Path,
    knowledge_snapshot_id: str,
    section_keys: tuple[str, ...] | None = None,
    include_pair_candidates: bool = False,
    related_dailymed_criterion_ids: list[str] | None = None,
    document_loader=load_governed_guideline_document,
) -> tuple[GovernedGuidelineDocument, list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Load governed guideline document and extract generic recommendation candidates.

    Does not read guideline_optimizer_rules.json or other legacy JSON catalogs.
    """
    document = document_loader(corpus_path=corpus_path)
    extracted = extract_guideline_candidates_from_document(document, section_keys=section_keys)
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for candidate in extracted:
        criterion, ev = guideline_candidate_to_structured_criterion(
            document=document,
            candidate=candidate,
            knowledge_snapshot_id=knowledge_snapshot_id,
        )
        section_text = require_guideline_section(document, candidate.section_key)
        fidelity_ok, _ = validate_source_fidelity(criterion=criterion, section_text=section_text)
        criterion["sourceFidelityValidated"] = fidelity_ok
        criteria.append(criterion)
        evidence.append(ev)

    if include_pair_candidates:
        pair_candidates = extract_guideline_pair_candidates_from_document(
            document,
            section_keys=section_keys,
        )
        for candidate in pair_candidates:
            criterion, ev_records = guideline_pair_candidate_to_structured_criterion(
                document=document,
                candidate=candidate,
                knowledge_snapshot_id=knowledge_snapshot_id,
                related_dailymed_criterion_ids=related_dailymed_criterion_ids,
            )
            section_text = require_guideline_section(document, candidate.section_key)
            fidelity_ok, _ = validate_source_fidelity(criterion=criterion, section_text=section_text)
            criterion["sourceFidelityValidated"] = fidelity_ok
            criteria.append(criterion)
            evidence.extend(ev_records)
    return document, criteria, evidence
