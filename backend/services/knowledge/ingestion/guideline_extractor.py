"""Generic recommendation extraction from governed guideline section text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from backend.services.knowledge.ingestion.condition_terminology import normalize_source_token
from backend.services.knowledge.ingestion.medication_concept_terminology import (
    extract_absent_rxclass_keywords_from_source,
)
from backend.services.knowledge.ingestion.patient_fact_binding import bind_concept_to_patient_facts
from backend.services.knowledge.ingestion.versions import GUIDELINE_EXTRACTOR_VERSION

_RECOMMENDATION_CLASS_RE = re.compile(
    r"\(Class\s+(?P<class>[IVX]+[a-b]?)\s*;\s*Level of Evidence\s+(?P<level>[A-C](?:[-+][A-Z]+)?)\)\.?",
    re.IGNORECASE,
)
_STRONG_RECOMMENDATION_RE = re.compile(r"\bis recommended\b", re.IGNORECASE)
_WEAK_RECOMMENDATION_RE = re.compile(r"\bmay be (?:used|considered)\b", re.IGNORECASE)
_CHA2DS2_THRESHOLD_RE = re.compile(
    r"CHA2DS2-?VASc score of (\d+) or greater",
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
    applicability: dict[str, Any]
    route_id: str | None
    condition_keywords: list[str]
    requires_calculator: dict[str, Any]
    absent_rxclass_keywords: list[str]
    terminology_mappings: list[dict[str, Any]]
    patient_fact_binding_version: str | None
    extraction_confidence: str
    criterion_type: str = "guideline_gap"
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


def _extract_calculator_requirements(sentence: str) -> dict[str, Any]:
    match = _CHA2DS2_THRESHOLD_RE.search(sentence)
    if not match:
        return {}
    threshold = int(match.group(1))
    return {"cha2ds2_vasc_gte": threshold}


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


def _extraction_confidence(sentence: str, recommendation_class: str | None) -> str:
    if recommendation_class is None:
        return "requires_review"
    if _WEAK_RECOMMENDATION_RE.search(sentence) and not _STRONG_RECOMMENDATION_RE.search(sentence):
        return "requires_review"
    if _STRONG_RECOMMENDATION_RE.search(sentence):
        return "high"
    return "requires_review"


def extract_guideline_candidates_from_section(
    *,
    section_key: str,
    section_text: str,
    section_hierarchy: list[str] | None = None,
    route_id: str | None = None,
) -> list[ExtractedGuidelineCandidate]:
    """Extract recommendation sentences with class, evidence level, and source-backed gates."""
    if not section_text or not section_text.strip():
        return []

    candidates: list[ExtractedGuidelineCandidate] = []
    for sentence in re.split(r"(?<=\.)\s+", _preprocess_section_text(section_text)):
        original_span = sentence.strip()
        if not original_span:
            continue
        recommendation_class, evidence_level, source_strength = _extract_recommendation_metadata(original_span)
        confidence = _extraction_confidence(original_span, recommendation_class)
        if confidence == "requires_review":
            continue
        if not _STRONG_RECOMMENDATION_RE.search(original_span):
            continue

        calculator_requirements = _extract_calculator_requirements(original_span)
        absent_keywords, medication_mappings = extract_absent_rxclass_keywords_from_source(original_span)
        condition_keywords, condition_mappings, binding_version = _build_condition_keywords(original_span)
        terminology_mappings = condition_mappings + medication_mappings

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
                applicability={"kind": "all", "expressions": []},
                route_id=route_id,
                condition_keywords=condition_keywords,
                requires_calculator=calculator_requirements,
                absent_rxclass_keywords=absent_keywords,
                terminology_mappings=terminology_mappings,
                patient_fact_binding_version=binding_version,
                extraction_confidence=confidence,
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
