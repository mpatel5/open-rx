"""Generic drug-interaction sentence extraction from SPL section text."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from backend.services.knowledge.ingestion.versions import DDI_EXTRACTOR_VERSION

_INTERACTION_KEYWORDS = (
    "interaction",
    "interactions",
    "concomitant",
    "coadminister",
    "combined with",
    "concurrent use",
    "co-administration",
    "increases the risk",
    "increase the risk",
    "bleeding risk",
    "monitor inr",
    "affect hemostasis",
)

_NEGATIVE_PHRASES = (
    "no interaction",
    "not been studied",
    "has not been studied",
    "no clinically significant",
    "does not interact",
    "no known interaction",
)

_SECTION_STRENGTH = {
    "boxed_warning": "contraindicated",
    "contraindications": "contraindicated",
    "drug_interactions": "major",
    "warnings": "moderate",
    "warnings_and_precautions": "moderate",
}


@dataclass
class ExtractedDdiCandidate:
    section_key: str
    source_span_original: str
    source_span_normalized: str
    matched_interactant_token: str
    source_strength: str
    source_action: str
    label_role: str
    extractor_version: str = DDI_EXTRACTOR_VERSION

    def applicability(self) -> dict:
        return {
            "kind": "presence",
            "factType": "medication",
            "expected": True,
        }


def _normalize_span(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _has_interaction_language(sentence: str) -> bool:
    lower = sentence.lower()
    return any(keyword in lower for keyword in _INTERACTION_KEYWORDS)


def _is_negative_statement(sentence: str) -> bool:
    lower = sentence.lower()
    return any(phrase in lower for phrase in _NEGATIVE_PHRASES)


def _compile_token_pattern(tokens: list[str]) -> re.Pattern | None:
    cleaned = [re.escape(token.strip()) for token in tokens if token and token.strip()]
    if not cleaned:
        return None
    return re.compile(r"\b(" + "|".join(cleaned) + r")\b", re.IGNORECASE)


def _is_combination_product_false_positive(
    sentence: str,
    source_token: str,
    target_token: str,
) -> bool:
    lower = sentence.lower()
    source = source_token.lower()
    target = target_token.lower()
    combo_phrases = (
        f"{source} and {target}",
        f"{target} and {source}",
        f"{source}/{target}",
        f"{target}/{source}",
        f"{source}-{target}",
        f"{target}-{source}",
    )
    product_words = ("tablet", "tablets", "capsule", "capsules", "solution", "suspension", "product")
    return any(phrase in lower for phrase in combo_phrases) and any(word in lower for word in product_words)


def extract_ddi_candidates_from_section(
    *,
    section_key: str,
    section_text: str,
    source_ingredient: str,
    interactant_tokens: list[str],
    label_role: str,
) -> list[ExtractedDdiCandidate]:
    """Extract interaction sentences that mention a supplied interactant token."""
    if not section_text or not section_text.strip():
        return []

    pattern = _compile_token_pattern(interactant_tokens)
    if pattern is None:
        return []

    candidates: list[ExtractedDdiCandidate] = []
    for sentence in re.split(r"(?<=[.!?])\s+", section_text):
        original_span = sentence.strip()
        if not original_span:
            continue
        if section_key != "drug_interactions" and not _has_interaction_language(original_span):
            continue
        if _is_negative_statement(original_span):
            continue

        mentioned = {match.group(0).lower() for match in pattern.finditer(original_span)}
        if not mentioned:
            continue

        for token in mentioned:
            if _is_combination_product_false_positive(original_span, source_ingredient, token):
                continue
            if section_key in {"contraindications", "boxed_warning"}:
                interaction_terms = (
                    "concomitant",
                    "coadministered",
                    "combined with",
                    "interaction",
                    "interactions",
                    "avoid use with",
                    "should not be used with",
                )
                if not any(term in original_span.lower() for term in interaction_terms):
                    continue

            normalized_span = _normalize_span(original_span)
            candidates.append(
                ExtractedDdiCandidate(
                    section_key=section_key,
                    source_span_original=original_span,
                    source_span_normalized=normalized_span,
                    matched_interactant_token=token,
                    source_strength=_SECTION_STRENGTH.get(section_key, "moderate"),
                    source_action=normalized_span,
                    label_role=label_role,
                )
            )
    return candidates


def extract_ddi_candidates_from_spl(
    section_lists: dict[str, list[str]],
    *,
    source_ingredient: str,
    interactant_tokens: list[str],
    label_role: str,
    section_keys: tuple[str, ...] | None = None,
) -> list[ExtractedDdiCandidate]:
    from backend.services.knowledge.ingestion.ddi_section_selector import (
        DDI_INGESTION_SECTION_KEYS,
        iter_ddi_ingestion_sections,
    )

    keys = section_keys or DDI_INGESTION_SECTION_KEYS
    candidates: list[ExtractedDdiCandidate] = []
    seen: set[str] = set()
    for section_key, text in iter_ddi_ingestion_sections(section_lists):
        if section_key not in keys:
            continue
        for candidate in extract_ddi_candidates_from_section(
            section_key=section_key,
            section_text=text,
            source_ingredient=source_ingredient,
            interactant_tokens=interactant_tokens,
            label_role=label_role,
        ):
            fingerprint = hashlib.sha256(
                f"{candidate.label_role}|{candidate.section_key}|"
                f"{candidate.source_span_normalized}|{candidate.matched_interactant_token}".encode()
            ).hexdigest()
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            candidates.append(candidate)
    return candidates
