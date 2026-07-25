"""Generic contraindication sentence extraction from SPL section text."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from backend.services.knowledge.ingestion.condition_terminology import normalize_source_token
from backend.services.knowledge.ingestion.patient_fact_binding import bind_concept_to_patient_facts
from backend.services.knowledge.ingestion.versions import CI_EXTRACTOR_VERSION

_CONTRAINDICATION_MARKERS = (
    "contraindicated",
    "contraindication",
    "do not use in",
    "do not use during",
    "do not use ",
    "do not administer to",
    "should not be used in",
    "must not be used in",
    "not recommended in patients with",
    "is contraindicated in",
)

_NEGATIVE_PHRASES = (
    "not contraindicated",
    "no contraindication",
    "without evidence of clinically significant",
    "no known contraindication",
)

_STRICT_SECTIONS = {"contraindications", "boxed_warning"}

_SOURCE_CONDITION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"do not use (?:[a-z0-9-]+ )*during ([a-z][a-z-]*)", re.IGNORECASE),
    re.compile(r"contraindicated (?:in|during) ([a-z][a-z-]*)", re.IGNORECASE),
    re.compile(r"do not use in (?:patients with )?([a-z][a-z-]*)", re.IGNORECASE),
    re.compile(r"not recommended in patients with ([a-z][a-z-]*)", re.IGNORECASE),
    re.compile(r"should not be used in (?:patients with )?([a-z][a-z-]*)", re.IGNORECASE),
)


@dataclass
class ExtractedCiCandidate:
    section_key: str
    source_span_original: str
    source_span_normalized: str
    matched_condition_token: str
    condition_id: str
    applicability: dict[str, Any]
    trigger_id: str | None
    terminology_system: str
    terminology_version: str
    patient_fact_binding_version: str
    source_strength: str
    source_action: str
    criterion_type: str = "contraindication"
    extractor_version: str = CI_EXTRACTOR_VERSION


def _normalize_span(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _is_contraindication_sentence(sentence: str) -> bool:
    lower = sentence.lower()
    if any(phrase in lower for phrase in _NEGATIVE_PHRASES):
        return False
    return any(marker in lower for marker in _CONTRAINDICATION_MARKERS)


def _extract_condition_tokens_from_sentence(sentence: str) -> set[str]:
    tokens: set[str] = set()
    for pattern in _SOURCE_CONDITION_PATTERNS:
        for match in pattern.finditer(sentence):
            token = str(match.group(1) or "").strip().lower()
            if token and token not in {"patients", "patient", "the", "use"}:
                tokens.add(token)
    return tokens


def extract_ci_candidates_from_section(
    *,
    section_key: str,
    section_text: str,
) -> list[ExtractedCiCandidate]:
    """Extract contraindication sentences and bind source-derived condition tokens."""
    if not section_text or not section_text.strip():
        return []

    candidates: list[ExtractedCiCandidate] = []
    for sentence in re.split(r"(?<=[.;])\s+", section_text):
        original_span = sentence.strip()
        if not original_span:
            continue
        if section_key not in _STRICT_SECTIONS and not _is_contraindication_sentence(original_span):
            continue

        source_tokens = _extract_condition_tokens_from_sentence(original_span)
        if not source_tokens:
            continue

        normalized_span = _normalize_span(original_span)
        for token in sorted(source_tokens):
            concept = normalize_source_token(token)
            if concept is None:
                continue
            binding = bind_concept_to_patient_facts(concept["concept_id"])
            if binding is None:
                continue
            candidates.append(
                ExtractedCiCandidate(
                    section_key=section_key,
                    source_span_original=original_span,
                    source_span_normalized=normalized_span,
                    matched_condition_token=token,
                    condition_id=concept["concept_id"],
                    applicability=binding["applicability"],
                    trigger_id=binding.get("trigger_id"),
                    terminology_system=concept["terminology_system"],
                    terminology_version=concept["terminology_version"],
                    patient_fact_binding_version=binding["binding_version"],
                    source_strength="contraindicated",
                    source_action=normalized_span,
                )
            )
    return candidates


def extract_ci_candidates_from_spl(
    section_lists: dict[str, list[str]],
    *,
    section_keys: tuple[str, ...] | None = None,
) -> list[ExtractedCiCandidate]:
    from backend.services.knowledge.ingestion.ci_section_selector import (
        CI_INGESTION_SECTION_KEYS,
        iter_ci_ingestion_sections,
    )

    keys = section_keys or CI_INGESTION_SECTION_KEYS
    candidates: list[ExtractedCiCandidate] = []
    seen: set[str] = set()
    for section_key, text in iter_ci_ingestion_sections(section_lists):
        if section_key not in keys:
            continue
        for candidate in extract_ci_candidates_from_section(
            section_key=section_key,
            section_text=text,
        ):
            fingerprint = hashlib.sha256(
                f"{candidate.section_key}|{candidate.source_span_normalized}|"
                f"{candidate.condition_id}|{candidate.matched_condition_token}".encode()
            ).hexdigest()
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            candidates.append(candidate)
    return candidates
