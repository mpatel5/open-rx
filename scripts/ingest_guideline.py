#!/usr/bin/env python3
"""Ingest raw guideline or ISMP PDFs into governed evidence packages."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from backend.services.evidence.acquisition.guideline_ingest import (
    IngestStatus,
    ingest_guideline_pdf,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Ingest a raw PDF from Guidelines/ or ISMP/ into a governed data/evidence/ package."
        )
    )
    parser.add_argument("raw_pdf", help="Path to source.pdf under Guidelines/ or ISMP/")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing package only when explicitly requested.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable ingest outcome JSON.",
    )
    args = parser.parse_args(argv)

    outcome = ingest_guideline_pdf(args.raw_pdf, force=args.force)
    payload = {
        "status": outcome.status.value,
        "message": outcome.message,
        "raw_path": str(outcome.raw_path),
        "package_path": str(outcome.package_path) if outcome.package_path else None,
        "document_hash": outcome.document_hash,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(outcome.message)
        if outcome.package_path:
            print(f"package: {outcome.package_path}")
        if outcome.document_hash:
            print(f"document_hash: {outcome.document_hash}")

    if outcome.status == IngestStatus.FAILED:
        return 2
    if outcome.status == IngestStatus.CONFLICT:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
