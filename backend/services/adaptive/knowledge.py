"""Gather DailyMed + retrieved reproductive knowledge for medications."""

from __future__ import annotations

from typing import Any

from backend.services.adaptive.signals import extract_label_signals
from backend.services.safety.allergies import _get_label_sections_for_med, _normalize

# Sections used for monitoring-lab extraction (beyond the allergy subset).
_MONITORING_SECTION_KEYS = (
    "boxed_warning",
    "contraindications",
    "warnings",
    "warnings_and_precautions",
    "dosage_and_administration",
    "use_in_specific_populations",
    "laboratory_tests",
    "lactation",
    "dosing_excerpt",
)


def _merge_section_value(sections: dict[str, Any], key: str, value: Any) -> None:
    if value is None or value == "" or value == []:
        return
    existing = sections.get(key)
    if not existing:
        sections[key] = value
        return
    if isinstance(existing, list) and isinstance(value, list):
        sections[key] = existing + [item for item in value if item not in existing]
    elif isinstance(existing, list) and value not in existing:
        sections[key] = existing + [value]
    elif isinstance(value, list):
        sections[key] = [existing, *[item for item in value if item != existing]]


def _enrich_monitoring_sections(
    sections: dict[str, Any],
    *,
    doc: dict[str, Any],
    fetch_remote: bool,
) -> dict[str, Any]:
    """Fill monitoring-relevant sections from dose docs and/or DailyMed SPL."""
    enriched = dict(sections or {})
    raw = doc.get("label_sections") or {}
    for key in _MONITORING_SECTION_KEYS:
        if key in raw:
            _merge_section_value(enriched, key, raw.get(key))

    setid = doc.get("setid")
    if fetch_remote and setid and not (
        enriched.get("dosage_and_administration")
        or enriched.get("laboratory_tests")
        or enriched.get("use_in_specific_populations")
    ):
        try:
            from backend.services.evidence.dailymed import fetch_label_sections

            fetched = fetch_label_sections(setid) or {}
            if not fetched.get("error"):
                for key, value in fetched.items():
                    if key.startswith("_"):
                        continue
                    _merge_section_value(enriched, key, value)
                if not enriched.get("_reference_url"):
                    enriched["_reference_url"] = (
                        doc.get("reference_url")
                        or f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}"
                    )
        except Exception:
            pass

    dosing_excerpt = doc.get("dosing_excerpt") or ""
    if dosing_excerpt:
        _merge_section_value(enriched, "dosing_excerpt", dosing_excerpt)

    return enriched


def _medication_dict(name: str) -> dict[str, Any]:
    from backend.services.med_name_normalize import normalize_medication_name

    norm = normalize_medication_name(name)
    display = norm["display_name"] or str(name or "").strip()
    med: dict[str, Any] = {
        "raw_name": display,
        "generic_name": display.lower(),
    }
    if norm["normalized"]:
        med["source_name"] = norm["source_name"]
        med["name_normalized"] = True
        med["normalization_reason"] = norm["normalization_reason"]
    return med


def load_medication_knowledge(
    medications: list[str],
    *,
    label_sections_cache: dict[str, dict] | None = None,
    dose_documents: dict | None = None,
    fetch_remote: bool = True,
) -> list[dict[str, Any]]:
    """
    Build per-medication knowledge packets:

    DailyMed sections + dosing excerpt → structured signals for the adaptive
    trigger engine. Pregnancy/lactation signals and monitoring lab requests
    come from label text, not curated med→lab catalogs.

    Monitoring labs are extracted at adaptive-engine time from fetched label
    sections (Warnings, Dosage & Administration, Specific Populations,
    Laboratory Tests, dosing excerpt). Durable SPL-ingest indexing of
    monitoring labs is a later optimization if latency becomes an issue.
    """
    if dose_documents is None:
        try:
            from backend.dose_rule_db import load_dose_documents

            dose_documents = load_dose_documents()
        except Exception:
            dose_documents = {}

    packets: list[dict[str, Any]] = []
    for name in medications or []:
        med = _medication_dict(name)
        if not med["raw_name"]:
            continue
        ingredient = _normalize(med["generic_name"])

        sections: dict[str, Any] = {}
        doc = (dose_documents or {}).get(ingredient) or {}

        if label_sections_cache is not None and not fetch_remote:
            sections = dict(label_sections_cache.get(ingredient) or {})
        elif fetch_remote:
            sections = _get_label_sections_for_med(
                med,
                dose_documents=dose_documents,
                label_sections_cache=label_sections_cache,
            ) or {}
            # Prefer setid from local dose documents when search ranking misses.
            if not any(sections.get(k) for k in ("boxed_warning", "contraindications", "warnings")):
                setid = doc.get("setid")
                if setid:
                    try:
                        from backend.services.evidence.dailymed import fetch_label_sections

                        fetched = fetch_label_sections(setid) or {}
                        if not fetched.get("error"):
                            sections = {
                                **fetched,
                                "_reference_url": doc.get("reference_url")
                                or f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}",
                            }
                    except Exception:
                        pass

        sections = _enrich_monitoring_sections(
            sections,
            doc=doc,
            fetch_remote=fetch_remote and label_sections_cache is None,
        )

        dosing_excerpt = doc.get("dosing_excerpt") or sections.get("dosing_excerpt") or ""
        if isinstance(dosing_excerpt, list):
            dosing_excerpt = " ".join(str(item) for item in dosing_excerpt if item)

        signals = extract_label_signals(
            sections,
            extra_text=dosing_excerpt or None,
            curated_triggers=set(),
        )
        reference_url = sections.get("_reference_url") or doc.get("reference_url")

        packets.append(
            {
                "medication": med["raw_name"],
                "ingredient": ingredient,
                "signals": signals,
                "reference_url": reference_url,
                "setid": doc.get("setid"),
                "source": "dailymed" if signals.get("has_label_text") else "limited",
            }
        )
    return packets
