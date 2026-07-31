#!/usr/bin/env python3
"""Index governed data/evidence guideline packages into openrx_guidelines.db."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from backend.paths import PROJECT_ROOT
from backend.services.evidence.evidence_package_rag import (
    DEFAULT_INGEST_REPORT,
    discover_evidence_packages,
    index_evidence_packages,
    load_ingest_report_packages,
)
from backend.services.evidence.guidelines_db import chunk_count, index_version_label

REPORT_PATH = PROJECT_ROOT / "data" / "mappings" / "guideline_evidence_index_report.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Index governed evidence packages into the guideline RAG database",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--ingest-report",
        nargs="?",
        const=str(DEFAULT_INGEST_REPORT),
        metavar="PATH",
        help="Index packages listed in the downloads intake ingest report (default path)",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Index every package under data/evidence/ with metadata.json + extracted.txt",
    )
    group.add_argument(
        "--package",
        action="append",
        metavar="PATH",
        help="Index one evidence package directory (repeatable)",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable report JSON")
    args = parser.parse_args(argv)

    before = chunk_count()
    if args.all:
        packages = discover_evidence_packages()
    elif args.package:
        packages = discover_evidence_packages(package_paths=[Path(p) for p in args.package])
    else:
        report_path = Path(args.ingest_report) if args.ingest_report else DEFAULT_INGEST_REPORT
        packages = load_ingest_report_packages(report_path)

    result = index_evidence_packages(packages)
    after = chunk_count()

    report = {
        "summary": {
            **result,
            "chunks_before": before,
            "chunks_after": after,
            "chunks_added_net": after - before,
            "index_version": index_version_label(),
        }
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = report["summary"]

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            "Evidence guideline index update:\n"
            f"  packages indexed: {summary['packages_indexed']}/{summary['packages_requested']}\n"
            f"  chunks indexed: {summary['chunks_indexed']}\n"
            f"  chunks in db: {summary['chunks_before']} -> {summary['chunks_after']}\n"
            f"  skipped: {summary['packages_skipped']}"
        )
        if summary.get("skipped"):
            for item in summary["skipped"][:5]:
                print(f"    - {item['package']}: {item['reason']}")
        print(f"\nReport: {REPORT_PATH.relative_to(PROJECT_ROOT)}")

    return 0 if summary["packages_skipped"] == 0 or summary["packages_indexed"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
