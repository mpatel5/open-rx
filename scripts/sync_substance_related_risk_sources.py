#!/usr/bin/env python3
"""
Sync governed Substance & Medication Safety official source materials.

Usage:
    python scripts/sync_substance_related_risk_sources.py
    python scripts/sync_substance_related_risk_sources.py --dry-run
    python scripts/sync_substance_related_risk_sources.py --no-fda-discovery
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.knowledge.sources.substance_related_risk.sync import (  # noqa: E402
    sync_substance_source_catalog,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download and register governed substance_related_risk official sources.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Run sync without writing registry.")
    parser.add_argument(
        "--no-fda-discovery",
        action="store_true",
        help="Skip FDA drug-safety-communications index discovery.",
    )
    args = parser.parse_args()
    report = sync_substance_source_catalog(
        dry_run=args.dry_run,
        discover_fda=not args.no_fda_discovery,
    )
    print(json.dumps(report.to_dict(), indent=2))


if __name__ == "__main__":
    main()
