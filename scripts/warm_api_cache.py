#!/usr/bin/env python3
"""
Warm per-vendor API cache DBs for common drugs and allergy terms.

Calls the same API paths as a pipeline run so later requests hit SQLite instead
of the network. Run weekly (or after deploy) to refresh TTLs.

Example cron (Sunday 3am):
    0 3 * * 0 cd ~/Desktop/open-rx && PYTHONPATH=. python scripts/warm_api_cache.py

Optional env:
    OPENRX_RXNORM_CACHE_DB=/path/to/openrx_rxnorm_cache.db
    OPENRX_DAILYMED_CACHE_DB=/path/to/openrx_dailymed_cache.db
    OPENRX_OPENFDA_CACHE_DB=/path/to/openrx_openfda_cache.db
    OPENRX_COSTPLUS_DB=/path/to/openrx_costplus.db
    OPENRX_REFERENCES_DB=/path/to/openrx_references.db
    OPENRX_DOSE_RULES_DB=/path/to/openrx_dose_rules.db
    OPENRX_TTL_RXNORM_HOURS=1440
    OPENRX_TTL_DAILYMED_HOURS=336
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.evidence.dailymed import fetch_label_sections, search_dailymed
from backend.services.evidence.openfda import fetch_label_sections as openfda_label_sections
from backend.services.evidence.openfda import summarize_reaction_frequency
from backend.data.cache_warm_list import load_cache_warm_names
from backend.services.normalization.rxnorm import lookup_drug_name, prefetch_rxnorm_metadata
from backend.pipeline.cache import begin_request_evidence, reset_request_evidence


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Warm OpenRx API cache databases for common drugs.")
    parser.add_argument(
        "--rxnorm-only",
        action="store_true",
        help="Only warm RxNorm lookups (skip DailyMed and openFDA).",
    )
    parser.add_argument(
        "--no-allergens",
        action="store_true",
        help="Use dose seed ingredients only (skip common allergy terms).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Warm at most N names (0 = all).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print names that would be warmed without calling APIs.",
    )
    args = parser.parse_args()

    names = load_cache_warm_names(include_allergens=not args.no_allergens)
    if args.limit > 0:
        names = names[: args.limit]

    print(f"Warming {len(names)} names (rxnorm_only={args.rxnorm_only}, dry_run={args.dry_run})")

    begin_request_evidence()
    stats = {"warmed": 0, "rxnorm_found": 0, "rxnorm_not_found": 0, "errors": 0}
    try:
        for index, name in enumerate(names, start=1):
            try:
                summary = warm_drug(name, rxnorm_only=args.rxnorm_only, dry_run=args.dry_run)
                stats["warmed"] += 1
                if summary.get("rxnorm") == "found":
                    stats["rxnorm_found"] += 1
                elif summary.get("rxnorm") == "not_found":
                    stats["rxnorm_not_found"] += 1
                print(f"  [{index}/{len(names)}] {json.dumps(summary)}")
            except Exception as exc:
                stats["errors"] += 1
                print(f"  [{index}/{len(names)}] ERROR {name}: {exc}")
    finally:
        reset_request_evidence()

    print(json.dumps(stats, indent=2))
    return 0 if stats["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
