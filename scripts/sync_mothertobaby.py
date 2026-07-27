#!/usr/bin/env python3
"""
Sync MotherToBaby fact sheets into data/reference/mothertobaby/fact_sheets.json.

Fetches the WordPress REST index, bumps catalog_version, and reseeds reference_db.

Usage:
    python scripts/sync_mothertobaby.py
    python scripts/sync_mothertobaby.py --dry-run
    OPENRX_SYNC_SKIP_RESEED=1 python scripts/sync_mothertobaby.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.evidence.mothertobaby import (  # noqa: E402
    CATALOG_PATH,
    load_mothertobaby_catalog,
)
from backend.services.evidence.mothertobaby_sync import (  # noqa: E402
    build_fact_sheet_catalog,
    fetch_fact_sheet_rows,
)
from scripts.sync_lib import bump_catalog_version, load_json, maybe_reseed, write_json  # noqa: E402


def _sheet_keys(catalog: dict) -> set[str]:
    return {
        str(sheet.get("slug") or sheet.get("url") or "")
        for sheet in (catalog.get("sheets") or [])
        if sheet.get("slug") or sheet.get("url")
    }


def sync_mothertobaby(*, dry_run: bool = False) -> dict:
    existing = load_json(CATALOG_PATH) if CATALOG_PATH.exists() else {}
    rows = fetch_fact_sheet_rows()
    payload = build_fact_sheet_catalog(rows, existing=existing)
    new_version = bump_catalog_version(payload)

    before_keys = _sheet_keys(existing)
    after_keys = _sheet_keys(payload)
    diff = {
        "added": sorted(after_keys - before_keys),
        "removed": sorted(before_keys - after_keys),
    }

    write_json(CATALOG_PATH, payload, dry_run=dry_run)
    if not dry_run:
        load_mothertobaby_catalog.cache_clear()

    summary = {
        "catalog": str(CATALOG_PATH),
        "catalog_version": new_version,
        "sheet_count": payload.get("sheet_count"),
        "diff": diff,
        "synced_at": payload.get("synced_at"),
    }
    print(summary)
    maybe_reseed(dry_run=dry_run)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync MotherToBaby fact sheets into the OpenRx reference catalog.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Show diff without writing or reseeding.")
    args = parser.parse_args()
    sync_mothertobaby(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
