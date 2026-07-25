"""Extract source-derived medication-pair guideline candidates."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from backend.services.knowledge.ingestion.clinical_action_semantics import classify_clinical_action_semantics
from backend.services.knowledge.ingestion.guideline_extractor import (
    ExtractedGuidelineCandidate,
    _build_condition_keywords,
    _extract_recommendation_metadata,
    _normalize_span,
    _preprocess_section_text,
)
from backend.services.knowledge.ingestion.medication_concept_terminology import (
    extract_qualifying_medication_concepts_from_source,
)
from backend.services.knowledge.ingestion.eligibility_expression_builder import (
    build_condition_presence_expression,
    extract_condition_presence_expression,
)
from backend.services.knowledge.ingestion.source_action_classification import classify_source_action
from backend.services.knowledge.ingestion.versions import GUIDELINE_EXTRACTOR_VERSION

_INTERVENTION_SENTENCE_RE = re.compile(
    r"\b(discontinuing|concomitant use|combined with)\b",
    re.IGNORECASE,
)
_ANTICOAGULANT_CONCEPT_IDS = {
    "oral_anticoagulant",
    "vitamin_k_antagonist",
    "direct_factor_xa_inhibitor",
    "direct_thrombin_inhibitor",
}


@dataclass
class ExtractedGuidelinePairCandidate(ExtractedGuidelineCandidate):
    subject_medication_concepts: list[dict[str, Any]] = field(default_factory=list)
    object_medication_concepts: list[dict[str, Any]] = field(default_factory=list)
    source_context_spans: list[str] = field(default_factory=list)
    clinical_action_semantics: list[str] = field(default_factory=list)
    primary_clinical_action_semantics: list[str] = field(default_factory=list)
    criterion_type: str = "guideline_medication_pair"
    automatic_pair_evaluation_eligible: bool = True


def _assign_pair_roles(
    section_text: str,
    concepts: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    intervention_text = " ".join(
        sentence
        for sentence in re.split(r"(?<=\.)\s+", section_text)
        if _INTERVENTION_SENTENCE_RE.search(sentence)
    )
    object_concepts = [
        concept
        for concept in concepts
        if concept["sourcePhrase"] in _normalize_span(intervention_text).lower()
        or concept["conceptId"] == "nonsteroidal_anti_inflammatory_drug"
    ]
    subject_concepts = [
        concept
        for concept in concepts
        if concept["conceptId"] in _ANTICOAGULANT_CONCEPT_IDS
        and concept not in object_concepts
    ]
    if not subject_concepts:
        subject_concepts = [
            concept for concept in concepts if concept["conceptId"] in _ANTICOAGULANT_CONCEPT_IDS
        ]
    if not object_concepts:
        object_concepts = [
            concept
            for concept in concepts
            if concept["conceptId"] not in _ANTICOAGULANT_CONCEPT_IDS
        ]
    return subject_concepts, object_concepts


def extract_guideline_pair_candidates_from_section(
    *,
    section_key: str,
    section_text: str,
    section_hierarchy: list[str] | None = None,
    route_id: str | None = None,
) -> list[ExtractedGuidelinePairCandidate]:
    if not section_text or not section_text.strip():
        return []

    sentences = [sentence.strip() for sentence in re.split(r"(?<=\.)\s+", _preprocess_section_text(section_text)) if sentence.strip()]
    primary_sentence = next(
        (
            sentence
            for sentence in sentences
            if _extract_recommendation_metadata(sentence)[0] is not None
            and classify_source_action(sentence).get("automaticPairEvaluationEligible")
        ),
        None,
    )
    if primary_sentence is None:
        return []

    recommendation_class, evidence_level, source_strength = _extract_recommendation_metadata(primary_sentence)
    classification = classify_source_action(primary_sentence)
    if not classification.get("automaticPairEvaluationEligible"):
        return []

    all_concepts, medication_mappings = extract_qualifying_medication_concepts_from_source(section_text)
    subject_concepts, object_concepts = _assign_pair_roles(section_text, all_concepts)
    if not subject_concepts or not object_concepts:
        return []

    condition_keywords, condition_mappings, binding_version = _build_condition_keywords(section_text)
    terminology_mappings = condition_mappings + medication_mappings
    semantics = classify_clinical_action_semantics(section_text)
    primary_semantics = classify_clinical_action_semantics(primary_sentence)
    context_spans = [sentence for sentence in sentences if sentence != primary_sentence]
    eligible_expression = extract_condition_presence_expression(primary_sentence)
    if eligible_expression is None:
        eligible_expression = extract_condition_presence_expression(section_text)
    if eligible_expression:
        condition_value = str(eligible_expression.get("value", "")).lower().strip()
        if condition_value == "af" or condition_value.startswith("af "):
            eligible_expression = build_condition_presence_expression("atrial fibrillation")
    if eligible_expression is None and condition_keywords:
        eligible_expression = build_condition_presence_expression(condition_keywords[0])

    return [
        ExtractedGuidelinePairCandidate(
            section_key=section_key,
            section_hierarchy=section_hierarchy or [],
            source_span_original=primary_sentence,
            source_span_normalized=_normalize_span(primary_sentence),
            recommendation_class=recommendation_class,
            evidence_level=evidence_level,
            source_strength=source_strength,
            source_action=primary_sentence,
            eligible_patient_expression=eligible_expression,
            route_id=route_id,
            condition_keywords=condition_keywords,
            qualifying_medication_concepts=all_concepts,
            terminology_mappings=terminology_mappings,
            patient_fact_binding_version=binding_version,
            extraction_confidence="high",
            source_action_classification=classification["sourceActionClassification"],
            automatic_gap_evaluation_eligible=False,
            criterion_type="guideline_medication_pair",
            review_required=True,
            permissive_language=list(classification["permissiveLanguage"]),
            mandatory_language=list(classification["mandatoryLanguage"]),
            subject_medication_concepts=subject_concepts,
            object_medication_concepts=object_concepts,
            source_context_spans=context_spans,
            clinical_action_semantics=list(semantics["clinicalActionSemantics"]),
            primary_clinical_action_semantics=list(primary_semantics["clinicalActionSemantics"]),
            automatic_pair_evaluation_eligible=True,
        )
    ]


def extract_guideline_pair_candidates_from_document(
    document,
    *,
    section_keys: tuple[str, ...] | None = None,
) -> list[ExtractedGuidelinePairCandidate]:
    from backend.services.knowledge.ingestion.guideline_section_selector import iter_guideline_sections

    candidates: list[ExtractedGuidelinePairCandidate] = []
    for section_key, section_text, hierarchy in iter_guideline_sections(document, section_keys=section_keys):
        candidates.extend(
            extract_guideline_pair_candidates_from_section(
                section_key=section_key,
                section_text=section_text,
                section_hierarchy=hierarchy,
                route_id=document.route_id,
            )
        )
    return candidates
