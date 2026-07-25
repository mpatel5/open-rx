"""Generic recommendation extraction from governed guideline section text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from backend.services.knowledge.ingestion.condition_terminology import normalize_source_token
from backend.services.knowledge.ingestion.eligibility_expression_builder import (
    extract_condition_presence_expression,
    extract_sex_specific_calculator_expression,
)
from backend.services.knowledge.ingestion.medication_concept_terminology import (
    extract_qualifying_medication_concepts_from_source,
)
from backend.services.knowledge.ingestion.patient_fact_binding import bind_concept_to_patient_facts
from backend.services.knowledge.ingestion.source_action_classification import classify_source_action
from backend.services.knowledge.ingestion.versions import GUIDELINE_EXTRACTOR_VERSION

_RECOMMENDATION_CLASS_RE = re.compile(
    r"\(Class\s+(?P<class>[IVX]+[a-b]?)\s*;\s*Level of Evidence\s+(?P<level>[A-C](?:[-+][A-Z]+)?)\)\.?",
    re.IGNORECASE,
)
_CONDITION_TOKEN_RE = re.compile(
    r"\b(atrial fibrillation|heart failure|pregnancy|renal impairment|anuria)\b",
    re.IGNORECASE,
)


@dataclass
class ExtractedGuidelineCandidate:
    section_key: str
    section_hierarchy: list[str]
    source_span_original: str
    source_span_normalized: str
    recommendation_class: str | None
    evidence_level: str | None
    source_strength: str
    source_action: str
    eligible_patient_expression: dict[str, Any] | None
    route_id: str | None
    condition_keywords: list[str]
    qualifying_medication_concepts: list[dict[str, Any]]
    terminology_mappings: list[dict[str, Any]]
    patient_fact_binding_version: str | None
    extraction_confidence: str
    source_action_classification: str
    automatic_gap_evaluation_eligible: bool = False
    criterion_type: str = "guideline_recommendation"
    review_required: bool = True
    permissive_language: list[str] = field(default_factory=list)
    mandatory_language: list[str] = field(default_factory=list)
    extractor_version: str = GUIDELINE_EXTRACTOR_VERSION


def _normalize_span(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _preprocess_section_text(text: str) -> str:
    """Keep recommendation-class parentheticals attached to the preceding sentence."""
    return re.sub(r"\.\s*\(Class\s+", " (Class ", text or "")


def _extract_recommendation_metadata(sentence: str) -> tuple[str | None, str | None, str]:
    match = _RECOMMENDATION_CLASS_RE.search(sentence)
    if not match:
        return None, None, "unknown"
    rec_class = f"class_{match.group('class').lower()}"
    evidence_level = match.group("level").upper()
    return rec_class, evidence_level, rec_class


def _build_condition_keywords(sentence: str) -> tuple[list[str], list[dict[str, Any]], str | None]:
    mappings: list[dict[str, Any]] = []
    keywords: list[str] = []
    binding_version: str | None = None
    seen: set[str] = set()
    for token_match in _CONDITION_TOKEN_RE.finditer(sentence):
        token = token_match.group(1)
        concept = normalize_source_token(token)
        if concept is None:
            continue
        binding = bind_concept_to_patient_facts(concept["concept_id"])
        if binding is None:
            continue
        mappings.append(
            {
                "sourceToken": token.lower(),
                "conceptId": concept["concept_id"],
                "terminologySystem": concept["terminology_system"],
                "terminologyVersion": concept["terminology_version"],
                "patientFactBindingVersion": binding["binding_version"],
            }
        )
        binding_version = binding["binding_version"]
        for alias in (token.lower(), concept["concept_id"].replace("_", " ")):
            if alias not in seen:
                seen.add(alias)
                keywords.append(alias)
    return keywords, mappings, binding_version


def _extract_eligible_patient_expression(sentence: str) -> dict[str, Any] | None:
    return extract_sex_specific_calculator_expression(sentence) or extract_condition_presence_expression(
        sentence
    )


def _gap_evaluation_prerequisites_met(
    *,
    classification: dict[str, Any],
    eligible_expression: dict[str, Any] | None,
    qualifying_concepts: list[dict[str, Any]],
) -> bool:
    if not classification.get("automaticGapEvaluationEligible"):
        return False
    if eligible_expression is None:
        return False
    if not qualifying_concepts:
        return False
    return True


def extract_guideline_candidates_from_section(
    *,
    section_key: str,
    section_text: str,
    section_hierarchy: list[str] | None = None,
    route_id: str | None = None,
) -> list[ExtractedGuidelineCandidate]:
    """Extract recommendation sentences with class, evidence level, and source-action classification."""
    if not section_text or not section_text.strip():
        return []

    candidates: list[ExtractedGuidelineCandidate] = []
    for sentence in re.split(r"(?<=\.)\s+", _preprocess_section_text(section_text)):
        original_span = sentence.strip()
        if not original_span:
            continue
        recommendation_class, evidence_level, source_strength = _extract_recommendation_metadata(original_span)
        if recommendation_class is None:
            continue

        classification = classify_source_action(original_span)
        eligible_expression = _extract_eligible_patient_expression(original_span)
        qualifying_concepts, medication_mappings = extract_qualifying_medication_concepts_from_source(
            original_span
        )
        condition_keywords, condition_mappings, binding_version = _build_condition_keywords(original_span)
        terminology_mappings = condition_mappings + medication_mappings

        gap_eligible = _gap_evaluation_prerequisites_met(
            classification=classification,
            eligible_expression=eligible_expression,
            qualifying_concepts=qualifying_concepts,
        )
        if gap_eligible:
            criterion_type = "guideline_gap"
            extraction_confidence = "high"
            review_required = True
        elif classification["sourceActionClassification"] == "optional_or_reasonable_strategy":
            criterion_type = "guideline_recommendation"
            extraction_confidence = "requires_review"
            review_required = True
        elif classification["sourceActionClassification"] == "mandatory_treatment_requirement":
            criterion_type = "guideline_recommendation"
            extraction_confidence = "requires_review"
            review_required = True
        else:
            continue

        candidates.append(
            ExtractedGuidelineCandidate(
                section_key=section_key,
                section_hierarchy=section_hierarchy or [],
                source_span_original=original_span,
                source_span_normalized=_normalize_span(original_span),
                recommendation_class=recommendation_class,
                evidence_level=evidence_level,
                source_strength=source_strength,
                source_action=original_span,
                eligible_patient_expression=eligible_expression,
                route_id=route_id,
                condition_keywords=condition_keywords,
                qualifying_medication_concepts=qualifying_concepts,
                terminology_mappings=terminology_mappings,
                patient_fact_binding_version=binding_version,
                extraction_confidence=extraction_confidence,
                source_action_classification=classification["sourceActionClassification"],
                automatic_gap_evaluation_eligible=gap_eligible,
                criterion_type=criterion_type,
                review_required=review_required,
                permissive_language=list(classification["permissiveLanguage"]),
                mandatory_language=list(classification["mandatoryLanguage"]),
            )
        )
    return candidates


def extract_guideline_candidates_from_document(
    document,
    *,
    section_keys: tuple[str, ...] | None = None,
) -> list[ExtractedGuidelineCandidate]:
    from backend.services.knowledge.ingestion.guideline_section_selector import iter_guideline_sections

    candidates: list[ExtractedGuidelineCandidate] = []
    for section_key, section_text, hierarchy in iter_guideline_sections(document, section_keys=section_keys):
        candidates.extend(
            extract_guideline_candidates_from_section(
                section_key=section_key,
                section_text=section_text,
                section_hierarchy=hierarchy,
                route_id=document.route_id,
            )
        )
    return candidates
