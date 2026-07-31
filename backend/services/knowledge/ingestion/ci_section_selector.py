"""Generic SPL section keys scanned by the DailyMed contraindication ingestion pipeline."""

from __future__ import annotations

CI_INGESTION_SECTION_KEYS: tuple[str, ...] = (
    "boxed_warning",
    "contraindications",
    "warnings",
    "warnings_and_precautions",
)


def iter_ci_ingestion_sections(section_lists: dict[str, list[str]]):
    """Yield (section_key, joined_text) for contraindication-relevant SPL sections present."""
    for section_key in CI_INGESTION_SECTION_KEYS:
        parts = section_lists.get(section_key) or []
        text = "\n\n".join(part.strip() for part in parts if part and part.strip()).strip()
        if text:
            yield section_key, text
