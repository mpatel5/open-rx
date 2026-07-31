"""API cache warming for RxNorm, DailyMed, and openFDA — shared by CLI script and pipeline."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed

from backend.db_cache import get_cached, has_fresh_cache
from backend.services.evidence.dailymed import fetch_label_sections, search_dailymed
from backend.services.evidence.openfda import fetch_label_sections as openfda_label_sections
from backend.services.evidence.openfda import summarize_reaction_frequency
from backend.services.normalization.rxnorm import lookup_drug_name, prefetch_rxnorm_metadata
from backend.services.clinical.allergy_detection import _clean_allergy_label


def _normalize_name(name: str) -> str:
    return name.strip().lower()


def is_rxnorm_cached(name: str) -> bool:
    """True when lookup_drug_name would hit SQLite (full-metadata lookup key)."""
    key = _normalize_name(name)
    if not key:
        return False
    return has_fresh_cache(f"rxnorm:lookup:full:{key}", "rxnorm") or has_fresh_cache(
        f"rxnorm:lookup:{key}", "rxnorm"
    )


def is_drug_fully_cached(name: str) -> bool:
    """True when RxNorm, DailyMed search/sections, and openFDA label/FAERS are cached."""
    key = _normalize_name(name)
    if not key or not is_rxnorm_cached(name):
        return False
    if not has_fresh_cache(f"dailymed:search:{key}", "DailyMed"):
        return False
    if not has_fresh_cache(f"openfda:label_sections:{key}", "openFDA"):
        return False
    if not has_fresh_cache(f"openfda:reaction_frequency:{key}", "openFDA"):
        return False

    search = get_cached(f"dailymed:search:{key}", source="DailyMed")
    if search is None:
        return False
    setid = (search.get("primary_match") or {}).get("setid")
    if setid and not has_fresh_cache(f"dailymed:sections:{setid}", "DailyMed"):
        return False
    return True


def warm_drug(name: str, *, rxnorm_only: bool = False, dry_run: bool = False) -> dict:
    """Warm SQLite cache entries for one drug or allergen name."""
    summary = {
        "name": name,
        "rxnorm": "skipped" if dry_run else "pending",
        "dailymed_search": "skipped" if dry_run or rxnorm_only else "pending",
        "dailymed_sections": "skipped" if dry_run or rxnorm_only else "pending",
        "openfda_label": "skipped" if dry_run or rxnorm_only else "pending",
        "openfda_faers": "skipped" if dry_run or rxnorm_only else "pending",
    }

    if dry_run:
        return summary

    rx = lookup_drug_name(name, log_label="warm RxNorm")
    summary["rxnorm"] = rx.get("status", "unknown")
    if rx.get("status") != "found":
        return summary

    rxcui = rx.get("rxcui")
    if rxcui:
        prefetch_rxnorm_metadata([rxcui], full_metadata=True)

    if rxnorm_only:
        return summary

    dm = search_dailymed(name)
    summary["dailymed_search"] = "found" if dm.get("primary_match") else "not_found"

    setid = (dm.get("primary_match") or {}).get("setid")
    if setid:
        fetch_label_sections(setid)
        summary["dailymed_sections"] = "ok"
    else:
        summary["dailymed_sections"] = "skipped"

    openfda_label_sections(name)
    summary["openfda_label"] = "ok"

    faers = summarize_reaction_frequency(name)
    summary["openfda_faers"] = "ok" if faers is not None else "empty"

    return summary


def warm_names(
    names: list[str],
    *,
    workers: int = 4,
    rxnorm_only: bool = False,
    skip_cached: bool = True,
    dry_run: bool = False,
) -> dict:
    """Warm many names in parallel; optionally skip entries already in SQLite."""
    stats: dict = {
        "warmed": 0,
        "skipped": 0,
        "rxnorm_found": 0,
        "rxnorm_not_found": 0,
        "errors": 0,
        "summaries": [],
    }

    to_warm: list[str] = []
    for name in names:
        cleaned = name.strip()
        if not cleaned:
            continue
        if skip_cached and not dry_run:
            cached = is_rxnorm_cached(cleaned) if rxnorm_only else is_drug_fully_cached(cleaned)
            if cached:
                stats["skipped"] += 1
                continue
        to_warm.append(cleaned)

    if not to_warm:
        return stats

    worker_count = max(1, min(workers, len(to_warm)))

    def _warm_one(drug_name: str) -> dict:
        return warm_drug(drug_name, rxnorm_only=rxnorm_only, dry_run=dry_run)

    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = {pool.submit(_warm_one, name): name for name in to_warm}
        for future in as_completed(futures):
            name = futures[future]
            try:
                summary = future.result()
                stats["warmed"] += 1
                stats["summaries"].append(summary)
                rx_status = summary.get("rxnorm")
                if rx_status == "found":
                    stats["rxnorm_found"] += 1
                elif rx_status == "not_found":
                    stats["rxnorm_not_found"] += 1
            except Exception as exc:
                stats["errors"] += 1
                stats["summaries"].append({"name": name, "error": str(exc)})

    return stats


def collect_regimen_warm_names(medications: list[dict], patient: dict | None) -> list[str]:
    """Drug names from the regimen plus allergy terms for RxNorm/evidence prefetch."""
    seen: set[str] = set()
    result: list[str] = []

    def _add(raw: str) -> None:
        cleaned = raw.strip()
        key = cleaned.lower()
        if not key or key in seen:
            return
        seen.add(key)
        result.append(cleaned)

    for med in medications:
        _add(med.get("generic_name") or med.get("raw_name") or "")

    for allergy in (patient or {}).get("allergies") or []:
        if isinstance(allergy, str):
            _add(_clean_allergy_label(allergy))

    return result


def warm_regimen_evidence(
    medications: list[dict],
    patient: dict | None,
    *,
    workers: int = 4,
    skip_cached: bool = True,
) -> dict:
    """Prefetch uncached evidence for the current pipeline regimen."""
    names = collect_regimen_warm_names(medications, patient)
    if not names:
        return {"warmed": 0, "skipped": 0, "rxnorm_found": 0, "rxnorm_not_found": 0, "errors": 0, "summaries": []}
    return warm_names(names, workers=workers, skip_cached=skip_cached)
