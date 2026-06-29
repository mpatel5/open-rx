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

from backend.data.cache_warm_list import load_cache_warm_names
from backend.pipeline.cache import begin_request_evidence, reset_request_evidence
from backend.pipeline.cache_warm import warm_names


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
        "--workers",
        type=int,
        default=4,
        help="Parallel workers for cache warming (default: 4).",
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

    print(
        f"Warming {len(names)} names "
        f"(rxnorm_only={args.rxnorm_only}, dry_run={args.dry_run}, workers={args.workers})"
    )

    begin_request_evidence()
    try:
        stats = warm_names(
            names,
            workers=args.workers,
            rxnorm_only=args.rxnorm_only,
            skip_cached=not args.dry_run,
            dry_run=args.dry_run,
        )
    finally:
        reset_request_evidence()

    for index, summary in enumerate(stats.get("summaries", []), start=1):
        print(f"  [{index}/{len(names)}] {json.dumps(summary)}")

    output = {key: value for key, value in stats.items() if key != "summaries"}
    print(json.dumps(output, indent=2))
    return 0 if stats["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
