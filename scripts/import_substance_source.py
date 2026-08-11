#!/usr/bin/env python3
"""
Import a manually downloaded official Substance & Medication Safety source artifact.

Usage:
    PYTHONPATH=. python scripts/import_substance_source.py \\
      --file /path/to/source.pdf \\
      --source-url "https://www.cdc.gov/overdose-prevention/hcp/clinical-guidance/index.html" \\
      --publisher CDC \\
      --source-type cdc_guideline \\
      --publication-date 2022-11-04

    PYTHONPATH=. python scripts/import_substance_source.py \\
      --file /path/to/tip63.pdf \\
      --source-url "https://store.samhsa.gov/product/tip-63-medications-opioid-use-disorder/PEP21-02-01-002" \\
      --publisher SAMHSA \\
      --source-type samhsa_tip \\
      --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.knowledge.sources.substance_related_risk.manual_intake import (  # noqa: E402
    APPROVED_PUBLISHERS,
    APPROVED_SOURCE_TYPES,
    import_substance_source_manual,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Register a manually downloaded official substance_related_risk source artifact.",
    )
    parser.add_argument("--file", required=True, type=Path, help="Path to the official PDF or HTML file.")
    parser.add_argument("--source-url", required=True, help="Official publisher source URL (HTTPS).")
    parser.add_argument(
        "--publisher",
        required=True,
        choices=sorted(APPROVED_PUBLISHERS.keys()),
        help="Approved publisher label.",
    )
    parser.add_argument(
        "--source-type",
        required=True,
        choices=sorted(APPROVED_SOURCE_TYPES.keys()),
        help="Approved manual intake source type.",
    )
    parser.add_argument("--title", help="Document title (defaults to profile title).")
    parser.add_argument("--document-identifier", help="Stable document identifier.")
    parser.add_argument("--document-version", help="Document version label.")
    parser.add_argument("--publication-date", help="Publication or revision date (YYYY-MM-DD).")
    parser.add_argument("--expected-hash", help="Optional SHA-256 hash to verify file integrity.")
    parser.add_argument("--metadata", type=Path, help="Optional JSON metadata sidecar.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview without writing.")
    args = parser.parse_args()

    report = import_substance_source_manual(
        file_path=args.file,
        source_url=args.source_url,
        publisher=args.publisher,
        source_type=args.source_type,
        title=args.title,
        document_identifier=args.document_identifier,
        document_version=args.document_version,
        publication_date=args.publication_date,
        expected_hash=args.expected_hash,
        metadata_path=args.metadata,
        dry_run=args.dry_run,
    )
    print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
