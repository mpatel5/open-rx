"""Generic section selection for governed guideline documents."""

from __future__ import annotations

from typing import Iterator

from backend.services.knowledge.ingestion.guideline_document import GovernedGuidelineDocument


def iter_guideline_sections(
    document: GovernedGuidelineDocument,
    *,
    section_keys: tuple[str, ...] | None = None,
) -> Iterator[tuple[str, str, list[str]]]:
    """Yield (section_key, section_text, hierarchy) for ingestion."""
    keys = section_keys or tuple(document.section_text)
    for section_key in keys:
        text = document.section_body(section_key)
        if not text:
            continue
        yield section_key, text, document.section_hierarchy.get(section_key, [])


def require_guideline_section(document: GovernedGuidelineDocument, section_key: str) -> str:
    text = document.section_body(section_key)
    if not text:
        raise ValueError(f"Missing required guideline section {section_key!r}.")
    return text
