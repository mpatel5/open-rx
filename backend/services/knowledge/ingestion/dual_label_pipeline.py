"""Dual-label DailyMed SPL → DDI StructuredCriterion ingestion orchestration."""

from __future__ import annotations

from typing import Any, Callable

from backend.services.knowledge.ingestion.ddi_candidate_builder import (
    build_supplemental_evidence,
    ddi_candidate_to_structured_criterion,
)
from backend.services.knowledge.ingestion.ddi_extractor import ExtractedDdiCandidate
from backend.services.knowledge.ingestion.spl_document import (
    GovernedSplDocument,
    resolve_spl_search_match,
    retrieve_governed_spl_document,
)
from backend.services.knowledge.ingestion.validation import validate_source_fidelity

_STRENGTH_RANK = {
    "contraindicated": 3,
    "major": 2,
    "moderate": 1,
    "minor": 0,
}


def _rank_candidate(candidate: ExtractedDdiCandidate) -> tuple[int, int]:
    role_rank = 1 if candidate.label_role == "subject" else 0
    strength_rank = _STRENGTH_RANK.get(candidate.source_strength, 0)
    return strength_rank, role_rank


def _select_primary_candidate(candidates: list[ExtractedDdiCandidate]) -> ExtractedDdiCandidate | None:
    if not candidates:
        return None
    return sorted(candidates, key=_rank_candidate, reverse=True)[0]


def ingest_dual_label_ddi_candidates(
    *,
    subject_ingredient: str,
    subject_codes: list[dict[str, str]],
    object_ingredient: str,
    object_codes: list[dict[str, str]],
    subject_interactant_tokens: list[str],
    object_interactant_tokens: list[str],
    knowledge_snapshot_id: str,
    subject_search_fn: Callable | None = None,
    subject_document_fetcher: Callable | None = None,
    object_search_fn: Callable | None = None,
    object_document_fetcher: Callable | None = None,
) -> tuple[
    GovernedSplDocument,
    GovernedSplDocument,
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """
    Resolve both ingredients → governed SPL documents → generic DDI candidates.

    Does not read curated interaction-pair catalogs or proof-slice criteria.
    """
    from backend.services.knowledge.ingestion.ddi_extractor import extract_ddi_candidates_from_spl

    subject_match = resolve_spl_search_match(subject_ingredient, search_fn=subject_search_fn)
    object_match = resolve_spl_search_match(object_ingredient, search_fn=object_search_fn)

    if subject_document_fetcher:
        subject_document = subject_document_fetcher(
            setid=subject_match["setid"],
            title=subject_match.get("title"),
            published_date=subject_match.get("published_date"),
        )
    else:
        subject_document = retrieve_governed_spl_document(
            setid=subject_match["setid"],
            title=subject_match.get("title"),
            published_date=subject_match.get("published_date"),
        )

    if object_document_fetcher:
        object_document = object_document_fetcher(
            setid=object_match["setid"],
            title=object_match.get("title"),
            published_date=object_match.get("published_date"),
        )
    else:
        object_document = retrieve_governed_spl_document(
            setid=object_match["setid"],
            title=object_match.get("title"),
            published_date=object_match.get("published_date"),
        )

    subject_candidates = extract_ddi_candidates_from_spl(
        subject_document.section_lists,
        source_ingredient=subject_ingredient,
        interactant_tokens=subject_interactant_tokens,
        label_role="subject",
    )
    object_candidates = extract_ddi_candidates_from_spl(
        object_document.section_lists,
        source_ingredient=object_ingredient,
        interactant_tokens=object_interactant_tokens,
        label_role="object",
    )

    all_candidates = subject_candidates + object_candidates
    primary = _select_primary_candidate(all_candidates)
    if primary is None:
        return subject_document, object_document, [], []

    primary_document = subject_document if primary.label_role == "subject" else object_document
    companion_document = object_document if primary.label_role == "subject" else subject_document

    criterion, evidence = ddi_candidate_to_structured_criterion(
        document=primary_document,
        candidate=primary,
        subject_codes=subject_codes,
        object_codes=object_codes,
        knowledge_snapshot_id=knowledge_snapshot_id,
        companion_document=companion_document,
    )

    supplemental_records: list[dict[str, Any]] = []
    for index, candidate in enumerate(all_candidates):
        if candidate is primary:
            continue
        document = object_document if candidate.label_role == "object" else subject_document
        supplemental = build_supplemental_evidence(
            document=document,
            candidate=candidate,
            criterion_id=criterion["id"],
            suffix=f"companion_{index}",
        )
        supplemental_records.append(supplemental)
        criterion["evidenceIds"].append(supplemental["id"])
        evidence.append(supplemental)

    section_text = primary_document.section_text(primary.section_key)
    fidelity_ok, _ = validate_source_fidelity(criterion=criterion, section_text=section_text)
    criterion["sourceFidelityValidated"] = fidelity_ok

    return subject_document, object_document, [criterion], evidence
