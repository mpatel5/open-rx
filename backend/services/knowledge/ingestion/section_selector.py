"""Generic SPL section keys scanned by the DailyMed ingestion pipeline."""

from __future__ import annotations

RENAL_INGESTION_SECTION_KEYS: tuple[str, ...] = (
    "contraindications",
    "warnings",
    "warnings_and_precautions",
    "dosage_and_administration",
    "use_in_specific_populations",
    "renal_dose",
    "specific_populations",
    "dosage",
)


def iter_renal_ingestion_sections(section_lists: dict[str, list[str]]):
    """Yield (section_key, joined_text) for all renal-relevant SPL sections present."""
    for section_key in RENAL_INGESTION_SECTION_KEYS:
        parts = section_lists.get(section_key) or []
        text = "\n\n".join(part.strip() for part in parts if part and part.strip()).strip()
        if text:
            yield section_key, text
