#!/usr/bin/env python3
"""
Refresh openrx_dose_rules.db from FDA DailyMed SPL labels.

All dose rules are parsed from label text — nothing is hardcoded in Python.

Usage:
    python scripts/refresh_dose_rules_from_dailymed.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.dose_rule_db import dose_rule_db_stats, seed_dose_rule_db


def main():
    print("Fetching DailyMed excerpts and re-parsing dose rules...")
    stats = seed_dose_rule_db(enrich_dailymed=True)
    print(json.dumps(stats, indent=2))
    by_source = stats.get("by_source", {})
    print(
        f"\nDone: {stats['rule_count']} rules parsed from "
        f"{stats.get('documents_with_excerpts', 0)} FDA label excerpts."
    )


if __name__ == "__main__":
    main()
