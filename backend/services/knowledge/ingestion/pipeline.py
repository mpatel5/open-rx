"""DailyMed SPL → candidate StructuredCriterion ingestion orchestration."""

from __future__ import annotations

from typing import Any, Callable

from backend.services.knowledge.ingestion.candidate_builder import candidate_to_structured_criterion
from backend.services.knowledge.ingestion.lab_threshold_extractor import (
    extract_lab_threshold_candidates_from_spl,
)
from backend.services.knowledge.ingestion.spl_document import (
    GovernedSplDocument,
    resolve_spl_search_match,
    retrieve_governed_spl_document,
)
from backend.services.knowledge.ingestion.validation import validate_source_fidelity


def ingest_medication_spl_candidates(
    *,
    ingredient_name: str,
    subject_codes: list[dict[str, str]],
    knowledge_snapshot_id: str,
    search_fn: Callable | None = None,
    document_fetcher: Callable | None = None,
) -> tuple[GovernedSplDocument, list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Resolve ingredient → governed SPL document → generic lab-threshold candidates.

    Does not read legacy clinical JSON catalogs or proof-slice criterion files.
    """
    match = resolve_spl_search_match(ingredient_name, search_fn=search_fn)
    if document_fetcher:
        document = document_fetcher(
            setid=match["setid"],
            title=match.get("title"),
            published_date=match.get("published_date"),
        )
    else:
        document = retrieve_governed_spl_document(
            setid=match["setid"],
            title=match.get("title"),
            published_date=match.get("published_date"),
        )

    extracted = extract_lab_threshold_candidates_from_spl(document.section_lists)
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for candidate in extracted:
        criterion, ev = candidate_to_structured_criterion(
            document=document,
            candidate=candidate,
            subject_codes=subject_codes,
            knowledge_snapshot_id=knowledge_snapshot_id,
        )
        section_text = document.section_text(candidate.section_key)
        fidelity_ok, _ = validate_source_fidelity(criterion=criterion, section_text=section_text)
        criterion["sourceFidelityValidated"] = fidelity_ok
        criteria.append(criterion)
        evidence.append(ev)
    return document, criteria, evidence
