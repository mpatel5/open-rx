"""Generic SPL section keys scanned by the DailyMed DDI ingestion pipeline."""

from __future__ import annotations

DDI_INGESTION_SECTION_KEYS: tuple[str, ...] = (
    "boxed_warning",
    "contraindications",
    "drug_interactions",
    "warnings",
    "warnings_and_precautions",
)


def iter_ddi_ingestion_sections(section_lists: dict[str, list[str]]):
    """Yield (section_key, joined_text) for DDI-relevant SPL sections present."""
    for section_key in DDI_INGESTION_SECTION_KEYS:
        parts = section_lists.get(section_key) or []
        text = "\n\n".join(part.strip() for part in parts if part and part.strip()).strip()
        if text:
            yield section_key, text
