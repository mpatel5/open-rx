"""Versioned medication-concept terminology for source-derived regimen gaps."""

from __future__ import annotations

from typing import Any

CLINICAL_MEDICATION_CONCEPT_TERMINOLOGY_VERSION = "clinical_medication_concept_terminology_v1"

# Maps source phrases to absent RxClass keywords only when the phrase appears in source text.
_SOURCE_PHRASE_TO_RXCLASS: dict[str, tuple[str, ...]] = {
    "vitamin k antagonist": ("vitamin k antagonist",),
    "direct factor xa inhibitor": ("direct factor xa inhibitor",),
    "direct thrombin inhibitor": ("direct thrombin inhibitor",),
    "oral anticoagulation": (
        "vitamin k antagonist",
        "direct factor xa inhibitor",
        "direct thrombin inhibitor",
    ),
}


def medication_terminology_version() -> str:
    return CLINICAL_MEDICATION_CONCEPT_TERMINOLOGY_VERSION


def extract_absent_rxclass_keywords_from_source(source_text: str) -> tuple[list[str], list[dict[str, Any]]]:
    """
    Extract absent medication-class keywords referenced in source language.

    Returns deduplicated keywords and provenance records for each mapping used.
    """
    lower = str(source_text or "").lower()
    keywords: list[str] = []
    mappings: list[dict[str, Any]] = []
    seen: set[str] = set()
    for phrase, rxclasses in _SOURCE_PHRASE_TO_RXCLASS.items():
        if phrase not in lower:
            continue
        for keyword in rxclasses:
            if keyword in seen:
                continue
            seen.add(keyword)
            keywords.append(keyword)
            mappings.append(
                {
                    "sourcePhrase": phrase,
                    "absentRxclassKeyword": keyword,
                    "terminologySystem": "openrx_medication_concept_v1",
                    "terminologyVersion": CLINICAL_MEDICATION_CONCEPT_TERMINOLOGY_VERSION,
                }
            )
    return keywords, mappings
