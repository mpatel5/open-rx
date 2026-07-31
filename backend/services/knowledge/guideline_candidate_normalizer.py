"""Normalize extracted recommendation candidates into reviewable artifacts (Phase 3.1b)."""

from __future__ import annotations

import copy
from typing import Any

from backend.models.guideline_criterion import profile_guideline_criterion
from backend.models.guideline_criterion_candidate import (
    UNPROMOTED_SNAPSHOT_ID,
    GuidelineCriterionCandidate,
    build_candidate_id,
    source_quote_hash,
)
from backend.services.knowledge.ingestion.guideline_candidate_builder import (
    guideline_candidate_to_structured_criterion,
)
from backend.services.knowledge.ingestion.guideline_document import GovernedGuidelineDocument
from backend.services.knowledge.ingestion.guideline_extractor import ExtractedGuidelineCandidate
from backend.services.knowledge.ingestion.guideline_section_selector import require_guideline_section
from backend.services.knowledge.ingestion.validation import validate_source_fidelity
from backend.services.knowledge.ingestion.versions import GUIDELINE_INGESTION_PIPELINE_VERSION


def _section_pages(document: GovernedGuidelineDocument, section_key: str) -> list[int]:
    # Governed evidence packages may add page anchors later; preserve empty list when absent.
    _ = document
    _ = section_key
    return []


def normalize_extracted_candidate(
    *,
    document: GovernedGuidelineDocument,
    extracted: ExtractedGuidelineCandidate,
    validation_results: dict[str, Any] | None = None,
) -> GuidelineCriterionCandidate:
    """Project one extracted recommendation into a reviewable candidate artifact."""
    drafted, _evidence = guideline_candidate_to_structured_criterion(
        document=document,
        candidate=extracted,
        knowledge_snapshot_id=UNPROMOTED_SNAPSHOT_ID,
    )
    drafted["lifecycleStatus"] = "extracted"
    drafted["validationMethod"] = "pending_source_validation"
    drafted["reviewRequired"] = True
    if not drafted.get("applicability"):
        drafted["applicability"] = {"kind": "all", "expressions": []}

    section_text = require_guideline_section(document, extracted.section_key)
    fidelity_ok, fidelity_gaps = validate_source_fidelity(
        criterion=drafted,
        section_text=section_text,
    )
    drafted["sourceFidelityValidated"] = fidelity_ok

    provenance = dict(drafted.get("sourceProvenance") or {})
    quote_hash = source_quote_hash(extracted.source_span_normalized)
    provenance["sourceQuoteHash"] = quote_hash
    drafted["sourceProvenance"] = provenance

    contract_profile: dict[str, Any] = {}
    try:
        contract_profile = profile_guideline_criterion(drafted).to_dict()
    except ValueError:
        contract_profile = {}

    merged_validation = dict(validation_results or {})
    merged_validation.setdefault("sourceFidelityValidated", fidelity_ok)
    if not fidelity_ok:
        merged_validation["sourceFidelityGaps"] = fidelity_gaps

    return GuidelineCriterionCandidate(
        candidate_id=build_candidate_id(
            section_key=extracted.section_key,
            guideline_id=document.document_id,
            source_span_normalized=extracted.source_span_normalized,
        ),
        guideline_id=document.document_id,
        guideline_version=document.version,
        source_section=extracted.section_key,
        source_pages=_section_pages(document, extracted.section_key),
        source_excerpt=extracted.source_span_original,
        condition=extracted.route_id,
        route_id=extracted.route_id,
        eligibility={
            "expression": drafted.get("applicability"),
            "conditionKeywords": drafted.get("requiresConditionKeywords") or [],
            "exclusions": drafted.get("exclusions"),
        },
        exclusions=drafted.get("exclusions"),
        recommended_action=drafted["sourceAction"],
        recommendation_class=provenance.get("recommendationClass"),
        evidence_level=provenance.get("evidenceLevel"),
        proposed_gap_interpretation={
            "derivationKind": (drafted.get("evaluatorDerivation") or {}).get("derivationKind"),
            "gapCondition": (drafted.get("evaluatorDerivation") or {}).get("gapCondition") or {},
            "pairCondition": (drafted.get("evaluatorDerivation") or {}).get("pairCondition") or {},
            "automaticGapEvaluationEligible": drafted.get("automaticGapEvaluationEligible"),
            "criterionType": drafted.get("criterionType"),
        },
        extraction_method=GUIDELINE_INGESTION_PIPELINE_VERSION,
        extraction_model_version=extracted.extractor_version,
        extraction_confidence=extracted.extraction_confidence,
        review_status="candidate",
        validation_results=merged_validation,
        source_provenance=provenance,
        source_quote_hash=quote_hash,
        document_hash=document.document_hash,
        drafted_criterion=drafted,
        contract_profile=contract_profile,
    )


def normalize_extracted_candidates(
    *,
    document: GovernedGuidelineDocument,
    extracted_candidates: list[ExtractedGuidelineCandidate],
    validation_by_span: dict[str, dict[str, Any]] | None = None,
) -> list[GuidelineCriterionCandidate]:
    validation_by_span = validation_by_span or {}
    normalized: list[GuidelineCriterionCandidate] = []
    for extracted in extracted_candidates:
        validation = validation_by_span.get(extracted.source_span_normalized, {})
        normalized.append(
            normalize_extracted_candidate(
                document=document,
                extracted=extracted,
                validation_results=validation,
            )
        )
    return normalized


def deduplicate_candidates(
    candidates: list[GuidelineCriterionCandidate],
) -> list[GuidelineCriterionCandidate]:
    """Deterministic deduplication by ``candidate_id`` (first occurrence wins)."""
    seen: set[str] = set()
    unique: list[GuidelineCriterionCandidate] = []
    for candidate in candidates:
        if candidate.candidate_id in seen:
            continue
        seen.add(candidate.candidate_id)
        unique.append(candidate)
    return unique


def clone_candidate(candidate: GuidelineCriterionCandidate) -> GuidelineCriterionCandidate:
    return GuidelineCriterionCandidate.from_dict(copy.deepcopy(candidate.to_dict()))
