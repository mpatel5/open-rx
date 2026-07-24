"""Generic contraindication sentence extraction from SPL section text."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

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


@dataclass
class ExtractedCiCandidate:
    section_key: str
    source_span_original: str
    source_span_normalized: str
    matched_condition_token: str
    condition_id: str
    applicability: dict[str, Any]
    trigger_id: str | None
    source_strength: str
    source_action: str
    criterion_type: str = "contraindication"
    extractor_version: str = CI_EXTRACTOR_VERSION


def _normalize_span(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _compile_token_pattern(tokens: list[str]) -> re.Pattern | None:
    cleaned = [re.escape(token.strip()) for token in tokens if token and token.strip()]
    if not cleaned:
        return None
    return re.compile(r"\b(" + "|".join(cleaned) + r")\b", re.IGNORECASE)


def _is_contraindication_sentence(sentence: str) -> bool:
    lower = sentence.lower()
    if any(phrase in lower for phrase in _NEGATIVE_PHRASES):
        return False
    return any(marker in lower for marker in _CONTRAINDICATION_MARKERS)


def extract_ci_candidates_from_section(
    *,
    section_key: str,
    section_text: str,
    condition_id: str,
    condition_match_tokens: list[str],
    applicability: dict[str, Any],
    trigger_id: str | None = None,
) -> list[ExtractedCiCandidate]:
    """Extract contraindication sentences that mention supplied condition tokens."""
    if not section_text or not section_text.strip():
        return []

    pattern = _compile_token_pattern(condition_match_tokens)
    if pattern is None:
        return []

    candidates: list[ExtractedCiCandidate] = []
    for sentence in re.split(r"(?<=[.;])\s+", section_text):
        original_span = sentence.strip()
        if not original_span:
            continue
        if section_key not in _STRICT_SECTIONS and not _is_contraindication_sentence(original_span):
            continue

        mentioned = {match.group(0).lower() for match in pattern.finditer(original_span)}
        if not mentioned:
            continue

        normalized_span = _normalize_span(original_span)
        token = sorted(mentioned)[0]
        candidates.append(
            ExtractedCiCandidate(
                section_key=section_key,
                source_span_original=original_span,
                source_span_normalized=normalized_span,
                matched_condition_token=token,
                condition_id=condition_id,
                applicability=applicability,
                trigger_id=trigger_id,
                source_strength="contraindicated",
                source_action=normalized_span,
            )
        )
    return candidates


def extract_ci_candidates_from_spl(
    section_lists: dict[str, list[str]],
    *,
    condition_id: str,
    condition_match_tokens: list[str],
    applicability: dict[str, Any],
    trigger_id: str | None = None,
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
            condition_id=condition_id,
            condition_match_tokens=condition_match_tokens,
            applicability=applicability,
            trigger_id=trigger_id,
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
