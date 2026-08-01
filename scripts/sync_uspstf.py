#!/usr/bin/env python3
"""Sync USPSTF Prevention TaskForce recommendations into local cache.

Usage:
    OPENRX_USPSTF_API_KEY=... python scripts/sync_uspstf.py
    python scripts/sync_uspstf.py --dry-run
    python scripts/sync_uspstf.py --force

Caches under data/evidence/preventive/uspstf/prevention_taskforce_api/.
Refresh uses ETag / Last-Modified when not forced.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env", override=True)

from backend.services.evidence.uspstf_api import (  # noqa: E402
    DEFAULT_CACHE_DIR,
    filter_recommendations,
    load_cached_payload,
    sync_recommendations,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync USPSTF Prevention TaskForce API cache")
    parser.add_argument("--dry-run", action="store_true", help="Fetch but do not write cache files")
    parser.add_argument("--force", action="store_true", help="Ignore conditional headers and re-download")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=DEFAULT_CACHE_DIR,
        help="Override cache directory",
    )
    parser.add_argument(
        "--sample-filter",
        action="store_true",
        help="After sync, print count for age=50 female grade A/B (smoke test)",
    )
    args = parser.parse_args()

    result = sync_recommendations(
        cache_dir=args.cache_dir,
        force=args.force,
        dry_run=args.dry_run,
    )
    print(
        f"USPSTF sync: {result.status} — {result.recommendation_count} specific recommendations "
        f"({result.cache_dir})"
    )

    if args.sample_filter and not args.dry_run:
        payload = load_cached_payload(args.cache_dir)
        if payload:
            sample = filter_recommendations(
                payload,
                age=50,
                sex="female",
                grades=["A", "B"],
            )
            print(f"Sample filter (50yo female, grades A/B): {len(sample)} recommendations")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
