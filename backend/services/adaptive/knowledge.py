"""Gather DailyMed + retrieved reproductive knowledge for medications."""

from __future__ import annotations

from typing import Any

from backend.services.adaptive.signals import extract_label_signals
from backend.services.evidence.mothertobaby import (
    fetch_mothertobaby_record,
    mothertobaby_indicates_pregnancy_concern,
    mothertobaby_supporting_ref,
)
from backend.services.clinical.allergy_detection import _get_label_sections_for_med, _normalize
from backend.services.clinical.reproductive_safety_detection import medlineplus_indicates_pregnancy_concern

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


def _resolve_mothertobaby_record(
    *,
    ingredient: str,
    display_name: str,
    mothertobaby_cache: dict[str, dict] | None,
    fetch_remote: bool,
) -> dict[str, Any] | None:
    """Prefer test cache, else live MotherToBaby lookup via resolve aliases."""
    cache = mothertobaby_cache or {}
    for key in (ingredient, display_name.lower(), display_name):
        cached = cache.get(key) if key else None
        if isinstance(cached, dict):
            return cached
    if not fetch_remote:
        return None
    # Try display name then normalized ingredient (Bactrim / SMX-TMP aliases).
    for query in (display_name, ingredient):
        if not query:
            continue
        try:
            record = fetch_mothertobaby_record(query)
        except Exception:
            record = None
        if record:
            return record
    return None


def _apply_mothertobaby_pregnancy_signal(
    signals: dict[str, Any],
    record: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """
    Pregnancy OR check: DailyMed remains primary label evidence; MotherToBaby
    can independently set pregnancy_risk when its fact sheet indicates concern.
    """
    if not mothertobaby_indicates_pregnancy_concern(record):
        return None

    sources = list(signals.get("pregnancy_risk_sources") or [])
    if signals.get("pregnancy_risk") and "dailymed" not in sources:
        sources.append("dailymed")

    signals["pregnancy_risk"] = True
    sections = signals.setdefault("signal_sections", {})
    if not sections.get("pregnancy_risk"):
        sections["pregnancy_risk"] = "mothertobaby"
    if "mothertobaby" not in sources:
        sources.append("mothertobaby")
    signals["pregnancy_risk_sources"] = sources
    return mothertobaby_supporting_ref(record)


def _resolve_medlineplus_record(
    *,
    med_name: str,
    ingredient: str | None = None,
    medlineplus_cache: dict[str, dict] | None,
    fetch_remote: bool,
) -> dict[str, Any] | None:
    cache = medlineplus_cache or {}
    for key in (
        str(med_name or "").strip().lower(),
        str(med_name or "").strip(),
        str(ingredient or "").strip().lower(),
        str(ingredient or "").strip(),
    ):
        if key and key in cache and isinstance(cache[key], dict):
            return cache[key]
    if not fetch_remote:
        return None
    try:
        from backend.services.evidence.medlineplus import fetch_medlineplus_drug

        return fetch_medlineplus_drug(str(med_name or "").strip())
    except Exception:
        return None


def _medlineplus_ref_from_record(record: dict[str, Any] | None) -> dict[str, Any] | None:
    """Best-effort MedlinePlus patient-education ref for question provenance."""
    if not record:
        return None
    url = (
        record.get("reference_url")
        or record.get("database_url")
        or record.get("url")
        or record.get("medlineplus_url")
    )
    title = (
        record.get("title")
        or record.get("document_title")
        or record.get("name")
    )
    if not url and not title:
        return None
    role = (
        "primary"
        if medlineplus_indicates_pregnancy_concern(record)
        else "supporting_validation"
    )
    return {
        "source": "MedlinePlus",
        "title": title,
        "url": url,
        "role": role,
    }


def _apply_medlineplus_pregnancy_signal(
    signals: dict[str, Any],
    record: dict[str, Any] | None,
) -> None:
    """
    Pregnancy OR check: MedlinePlus with pregnancy cues can independently set
    pregnancy_risk (agreement with DailyMed / MotherToBaby not required).
    """
    if not medlineplus_indicates_pregnancy_concern(record):
        return

    sources = list(signals.get("pregnancy_risk_sources") or [])
    # Preserve DailyMed contribution when it already set pregnancy_risk.
    if signals.get("pregnancy_risk") and "dailymed" not in sources:
        prior = (signals.get("signal_sections") or {}).get("pregnancy_risk")
        if prior not in {"mothertobaby", "medlineplus"}:
            sources.append("dailymed")

    signals["pregnancy_risk"] = True
    sections = signals.setdefault("signal_sections", {})
    if not sections.get("pregnancy_risk"):
        sections["pregnancy_risk"] = "medlineplus"
    if "medlineplus" not in sources:
        sources.append("medlineplus")
    signals["pregnancy_risk_sources"] = sources


def load_medication_knowledge(
    medications: list[str],
    *,
    label_sections_cache: dict[str, dict] | None = None,
    dose_documents: dict | None = None,
    mothertobaby_cache: dict[str, dict] | None = None,
    medlineplus_cache: dict[str, dict] | None = None,
    fetch_remote: bool = True,
) -> list[dict[str, Any]]:
    """
    Build per-medication knowledge packets:

    DailyMed sections + dosing excerpt → structured signals for the adaptive
    trigger engine. Pregnancy risk is OR-checked across DailyMed phrase signals,
    MotherToBaby fact sheets, and MedlinePlus pregnancy cues. Any one source
    alone can set pregnancy_risk. Monitoring lab requests come from label text,
    not curated med→lab catalogs.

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
        try:
            from backend.dose_rule_db import resolve_dose_document

            _resolved_key, doc = resolve_dose_document(ingredient, dose_documents)
        except Exception:
            doc = (dose_documents or {}).get(ingredient) or {}
        if not doc:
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
        if signals.get("pregnancy_risk"):
            signals["pregnancy_risk_sources"] = ["dailymed"]
        reference_url = sections.get("_reference_url") or doc.get("reference_url")

        # MotherToBaby: additional pregnancy check (any source can trigger).
        mtb_record = _resolve_mothertobaby_record(
            ingredient=ingredient,
            display_name=med["raw_name"],
            mothertobaby_cache=mothertobaby_cache,
            fetch_remote=fetch_remote,
        )
        # Only attach supporting_validation when MTB actually contributed concern.
        mothertobaby_ref = _apply_mothertobaby_pregnancy_signal(signals, mtb_record)

        # MedlinePlus: OR pregnancy check when title/summary has pregnancy cues.
        mp_record = _resolve_medlineplus_record(
            med_name=med["raw_name"],
            ingredient=ingredient,
            medlineplus_cache=medlineplus_cache,
            fetch_remote=fetch_remote,
        )
        _apply_medlineplus_pregnancy_signal(signals, mp_record)
        medlineplus_ref = _medlineplus_ref_from_record(mp_record)

        packets.append(
            {
                "medication": med["raw_name"],
                "ingredient": ingredient,
                "signals": signals,
                "reference_url": reference_url,
                "medlineplus_ref": medlineplus_ref,
                "mothertobaby_ref": mothertobaby_ref,
                "mothertobaby_record": mtb_record,
                "setid": doc.get("setid"),
                "source": "dailymed" if signals.get("has_label_text") else "limited",
            }
        )
    return packets


def _medlineplus_supporting_ref(med_name: str) -> dict[str, Any] | None:
    """Best-effort MedlinePlus patient-education ref for question provenance."""
    try:
        from backend.services.evidence.medlineplus import fetch_medlineplus_drug

        record = fetch_medlineplus_drug(str(med_name or "").strip())
    except Exception:
        return None
    return _medlineplus_ref_from_record(record)
