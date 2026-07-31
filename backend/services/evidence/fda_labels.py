"""
Fetch DailyMed SPL label sections for dose rules and clinical override references.
"""

from __future__ import annotations

from backend.db_cache import get_cached, set_cached
from backend.services.evidence.dailymed import (
    fetch_spl_section_lists,
    normalize_dailymed_reference_url,
    search_dailymed,
)

_DOSE_SECTION_KEYS = (
    "dosage",
    "renal_dose",
    "hepatic_dose",
    "specific_populations",
    "drug_interactions",
    "contraindications",
    "warnings",
    "geriatric_use",
    "lactation",
)


def fetch_label_sections(setid: str, max_chars_per_section: int = 4000) -> dict[str, str]:
    """Return dose-rule SPL sections keyed by section type (trimmed for rule parsing)."""
    cleaned = str(setid or "").strip()
    if not cleaned:
        return {}

    cache_key = f"dailymed:dose_sections:v1:{cleaned}:{int(max_chars_per_section)}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached.get("sections") or {}

    lists = fetch_spl_section_lists(cleaned)
    sections: dict[str, str] = {}
    for section_key in _DOSE_SECTION_KEYS:
        parts = lists.get(section_key) or []
        if section_key == "specific_populations":
            parts = parts or lists.get("use_in_specific_populations") or []
        if not parts:
            continue
        joined = "\n\n".join(parts)
        sections[section_key] = joined[:max_chars_per_section]

    set_cached(cache_key, "DailyMed", {"sections": sections})
    return sections


def fetch_dosing_excerpt(setid: str, max_chars: int = 6000) -> str | None:
    sections = fetch_label_sections(setid)
    chunks = []
    for key in ("dosage", "renal_dose", "hepatic_dose", "specific_populations"):
        if sections.get(key):
            chunks.append(sections[key])
    excerpt = "\n\n".join(chunks)[:max_chars] if chunks else None

    cache_key = f"dailymed:dosing:{setid}"
    set_cached(cache_key, "DailyMed", {"excerpt": excerpt})
    return excerpt


def fetch_ingredient_dosing_document(ingredient: str) -> dict | None:
    """Resolve DailyMed label and pull dosing + override-relevant SPL sections."""
    cache_key = f"dailymed:ingredient_dosing_doc:{ingredient.lower()}"
    cached = get_cached(cache_key, source="DailyMed")
    if cached is not None:
        return cached if cached.get("ingredient") else None

    result = search_dailymed(ingredient)
    label = result.get("primary_match")
    if not label:
        set_cached(cache_key, "DailyMed", {})
        return None

    setid = label.get("setid")
    sections = fetch_label_sections(setid) if setid else {}
    excerpt = fetch_dosing_excerpt(setid) if setid else None
    doc = {
        "ingredient": ingredient.lower(),
        "setid": setid,
        "title": label.get("title"),
        "reference_url": normalize_dailymed_reference_url(
            setid=setid,
            ingredient=ingredient,
        ),
        "dosing_excerpt": excerpt,
        "label_sections": sections,
        "source": "dailymed_spl",
    }
    set_cached(cache_key, "DailyMed", doc)
    return doc
