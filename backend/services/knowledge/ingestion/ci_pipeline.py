"""DailyMed SPL → contraindication StructuredCriterion ingestion orchestration."""

from __future__ import annotations

from typing import Any, Callable

from backend.services.knowledge.ingestion.ci_candidate_builder import ci_candidate_to_structured_criterion
from backend.services.knowledge.ingestion.ci_extractor import extract_ci_candidates_from_spl
from backend.services.knowledge.ingestion.spl_document import (
    GovernedSplDocument,
    resolve_spl_search_match,
    retrieve_governed_spl_document,
)
from backend.services.knowledge.ingestion.validation import validate_source_fidelity


def ingest_contraindication_spl_candidates(
    *,
    ingredient_name: str,
    subject_codes: list[dict[str, str]],
    condition_id: str,
    condition_match_tokens: list[str],
    applicability: dict[str, Any],
    knowledge_snapshot_id: str,
    trigger_id: str | None = None,
    search_fn: Callable | None = None,
    document_fetcher: Callable | None = None,
) -> tuple[GovernedSplDocument, list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Resolve ingredient → governed SPL document → generic contraindication candidates.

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

    extracted = extract_ci_candidates_from_spl(
        document.section_lists,
        condition_id=condition_id,
        condition_match_tokens=condition_match_tokens,
        applicability=applicability,
        trigger_id=trigger_id,
    )
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for candidate in extracted:
        criterion, ev = ci_candidate_to_structured_criterion(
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
