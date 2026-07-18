"""Gather DailyMed + retrieved reproductive knowledge for medications."""

from __future__ import annotations

from typing import Any

from backend.services.adaptive.signals import extract_label_signals
from backend.services.safety.allergies import _get_label_sections_for_med, _normalize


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
    trigger engine. Pregnancy/lactation signals come from label text, not
    curated catalogs.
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

        dosing_excerpt = doc.get("dosing_excerpt") or ""
        if dosing_excerpt and "dosing_excerpt" not in sections:
            sections = {**sections, "dosing_excerpt": dosing_excerpt}

        signals = extract_label_signals(
            sections,
            extra_text=dosing_excerpt,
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
