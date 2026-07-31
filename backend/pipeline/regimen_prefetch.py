"""Unified regimen evidence prefetch — one parallel pass per pipeline request."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from backend.pipeline.cache import (
    get_medlineplus_drug_cached,
    prefetch_openfda_label_sections,
    store_label_sections,
)
from backend.pipeline.cache_warm import collect_regimen_warm_names, warm_names
from backend.services.evidence.dailymed import fetch_label_sections, search_dailymed
from backend.services.evidence.openfda import summarize_reaction_frequency
from backend.services.normalization.rxnorm import _clean_lookup_name


@dataclass
class RegimenEvidencePrefetch:
    dailymed_cache: dict[str, dict]
    label_sections_cache: dict[str, dict]
    adverse_events_cache: dict[str, dict]
    medlineplus_cache: dict[str, dict]
    warm_stats: dict[str, Any] | None = None


def _fetch_drug_evidence(drug_name: str) -> tuple[dict, dict, dict]:
    dailymed_result = search_dailymed(drug_name)
    label_sections: dict = {}
    primary = dailymed_result.get("primary_match") or {}
    setid = primary.get("setid")
    if setid:
        label_sections = fetch_label_sections(setid)
        if label_sections.get("_reference_url") is None:
            label_sections["_reference_url"] = (
                f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={setid}"
            )
        store_label_sections(setid, label_sections)
        store_label_sections(drug_name, label_sections)
    adverse_events = summarize_reaction_frequency(drug_name)
    return dailymed_result, adverse_events, label_sections


def _unique_regimen_names(medications: list[dict], patient: dict | None) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for raw in collect_regimen_warm_names(medications, patient):
        key = raw.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        names.append(raw.strip())
    return names


def _unique_ingredients(medications: list[dict]) -> list[str]:
    seen: set[str] = set()
    for med in medications:
        if med.get("status") != "found":
            continue
        for item in med.get("related", {}).get("IN", []):
            if item:
                seen.add(_clean_lookup_name(item).strip().lower())
        fallback = (med.get("generic_name") or med.get("raw_name") or "").strip()
        if fallback:
            seen.add(_clean_lookup_name(fallback).strip().lower())
    return sorted(token for token in seen if token)


def _prefetch_medlineplus(names: list[str], medications: list[dict]) -> dict[str, dict]:
    cache: dict[str, dict] = {}
    med_by_key = {
        str(m.get("generic_name") or m.get("raw_name") or "").strip().lower(): m
        for m in medications
        if m.get("generic_name") or m.get("raw_name")
    }
    for name in names:
        key = name.lower()
        med = med_by_key.get(key) or {}
        record = get_medlineplus_drug_cached(
            name,
            rxcui=str(med.get("rxcui")) if med.get("rxcui") else None,
        )
        if record:
            cache[key] = record
    return cache


def prefetch_regimen_evidence(
    medications: list[dict],
    patient: dict | None = None,
    *,
    workers: int = 8,
    warm_sqlite: bool = True,
    include_medlineplus: bool = True,
) -> RegimenEvidencePrefetch:
    """
    Prefetch DailyMed, openFDA, and MedlinePlus for the current regimen in one pass.

    Replaces separate ``warm_regimen_evidence`` + ``_evidence_cache_for_medications`` calls.
    """
    names = _unique_regimen_names(medications, patient)
    warm_stats = None
    if warm_sqlite and names:
        warm_stats = warm_names(names, workers=min(workers, len(names)), skip_cached=True)

    evidence_cache: dict[str, tuple[dict, dict, dict]] = {}
    if names:
        worker_count = min(workers, len(names))
        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            futures = {pool.submit(_fetch_drug_evidence, name): name.lower() for name in names}
            for future in as_completed(futures):
                key = futures[future]
                try:
                    evidence_cache[key] = future.result()
                except Exception as exc:
                    evidence_cache[key] = (
                        {"error": str(exc), "primary_match": None, "alternative_matches": []},
                        {},
                        {},
                    )

    prefetch_openfda_label_sections(_unique_ingredients(medications))

    medlineplus_cache: dict[str, dict] = {}
    if include_medlineplus:
        medlineplus_cache = _prefetch_medlineplus(names, medications)

    return RegimenEvidencePrefetch(
        dailymed_cache={key: triple[0] for key, triple in evidence_cache.items()},
        label_sections_cache={
            key: triple[2] for key, triple in evidence_cache.items() if triple[2]
        },
        adverse_events_cache={key: triple[1] for key, triple in evidence_cache.items()},
        medlineplus_cache=medlineplus_cache,
        warm_stats=warm_stats,
    )
