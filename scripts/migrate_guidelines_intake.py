#!/usr/bin/env python3
"""Dry-run or execute migration of legacy Guidelines/ PDFs into governed intake layout."""

from __future__ import annotations

import argparse
import json
import sys

from backend.services.evidence.acquisition.guideline_raw_migration import (
    blocking_entries,
    execute_guidelines_raw_migration,
    plan_guidelines_raw_migration,
    unresolved_entries,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate legacy Guidelines/ PDFs into governed intake layout")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform the migration after a clean dry-run mapping.",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable report JSON")
    args = parser.parse_args(argv)

    planned = plan_guidelines_raw_migration()
    unresolved = unresolved_entries(planned)
    blocking = blocking_entries(planned)
    report = execute_guidelines_raw_migration(dry_run=not args.execute)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"planned={report['summary']['planned']} migrated={report['summary']['migrated']} skipped={report['summary']['skipped']}")
        if report.get("domain_casing_fix"):
            print(f"DOMAIN {report['domain_casing_fix']}")
        for entry in report["entries"]:
            if entry["status"] == "planned":
                print(f"PLAN {entry['original_path']} -> {entry['destination_path']}")
            elif entry["status"] == "migrated":
                print(f"MOVE {entry['original_path']} -> {entry['destination_path']}")
            else:
                print(f"SKIP {entry['original_path']}: {entry['status']} ({entry.get('notes')})")

    if blocking and args.execute:
        return 1
    if unresolved and not args.execute:
        print(
            f"warning: {len(unresolved)} skipped mappings "
            f"({len(blocking)} blocking); planned ADA entries can still migrate"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
