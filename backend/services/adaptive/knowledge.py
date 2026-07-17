"""Gather DailyMed + curated structured knowledge for medications."""

from __future__ import annotations

from typing import Any

from backend.reference_db import (
    load_lactation_rules_catalog,
    load_pregnancy_dose_rules_catalog,
)
from backend.services.adaptive.signals import extract_label_signals
from backend.services.safety.allergies import _get_label_sections_for_med, _normalize


def _medication_dict(name: str) -> dict[str, str]:
    raw = str(name or "").strip()
    return {"raw_name": raw, "generic_name": raw.lower()}


def _exact_ingredient_curated_triggers(med: dict, catalog: dict) -> set[str]:
    """Match curated rules by exact ingredient keyword (tight lists only)."""
    hits: set[str] = set()
    ingredient = _normalize(med.get("generic_name") or med.get("raw_name") or "")
    if not ingredient:
        return hits
    for rule in catalog.get("rules") or []:
        keywords = [_normalize(k) for k in (rule.get("ingredient_keywords") or []) if k]
        # Skip polluted class-overview keyword bags.
        if not keywords or len(keywords) > 12:
            continue
        if ingredient not in keywords:
            continue
        trigger_id = str(rule.get("trigger_id") or "")
        rule_id = str(rule.get("rule_id") or "")
        if trigger_id:
            hits.add(trigger_id)
        if "lactation" in rule_id or trigger_id in {"breastfeeding", "lactation"}:
            hits.add("lactation")
        if "pregnancy" in rule_id or trigger_id == "pregnancy":
            hits.add("pregnancy")
    return hits


def load_medication_knowledge(
    medications: list[str],
    *,
    label_sections_cache: dict[str, dict] | None = None,
    dose_documents: dict | None = None,
    fetch_remote: bool = True,
) -> list[dict[str, Any]]:
    """
    Build per-medication knowledge packets:

    DailyMed sections + dosing excerpt + curated pregnancy/lactation catalogs
    → structured signals for the adaptive trigger engine.
    """
    if dose_documents is None:
        try:
            from backend.dose_rule_db import load_dose_documents

            dose_documents = load_dose_documents()
        except Exception:
            dose_documents = {}

    pregnancy = load_pregnancy_dose_rules_catalog()
    lactation = load_lactation_rules_catalog()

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

        curated: set[str] = set()
        curated |= _exact_ingredient_curated_triggers(med, pregnancy)
        curated |= _exact_ingredient_curated_triggers(med, lactation)

        signals = extract_label_signals(
            sections,
            extra_text=dosing_excerpt,
            curated_triggers=curated,
        )
        reference_url = sections.get("_reference_url") or doc.get("reference_url")

        packets.append(
            {
                "medication": med["raw_name"],
                "ingredient": ingredient,
                "signals": signals,
                "reference_url": reference_url,
                "setid": doc.get("setid"),
                "source": "dailymed+curated" if signals.get("has_label_text") or curated else "limited",
            }
        )
    return packets
