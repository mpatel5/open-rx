#!/usr/bin/env python3
"""Batch ingest guideline PDFs into immutable KnowledgeRecords (staging only)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GUIDELINES_ROOT = REPO_ROOT / "Guidelines"
STAGING_MANIFEST = REPO_ROOT / "data" / "knowledge_snapshots" / "staging_ingest_manifest.json"


def discover_source_pdfs(limit: int | None = None) -> list[Path]:
    pdfs = sorted(GUIDELINES_ROOT.glob("**/source.pdf"))
    if limit is not None:
        return pdfs[:limit]
    return pdfs


def ingest_pdf(pdf_path: Path) -> dict:
    slug = pdf_path.parent.name
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts" / "ingest_guideline.py"),
        "--pdf",
        str(pdf_path),
        "--slug",
        slug,
        "--staging",
    ]
    completed = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
    return {
        "slug": slug,
        "pdf": str(pdf_path),
        "returncode": completed.returncode,
        "stdout": completed.stdout[-500:],
        "stderr": completed.stderr[-500:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch ingest guideline PDFs to staging knowledge.")
    parser.add_argument("--limit", type=int, default=10, help="Maximum PDFs to ingest this run")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    pdfs = discover_source_pdfs(limit=args.limit)
    if args.dry_run:
        print(json.dumps({"count": len(pdfs), "pdfs": [str(path) for path in pdfs]}, indent=2))
        return 0

    results = [ingest_pdf(path) for path in pdfs]
    manifest = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "staging_only": True,
        "results": results,
    }
    STAGING_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    STAGING_MANIFEST.write_text(json.dumps(manifest, indent=2))
    failures = [row for row in results if row["returncode"] != 0]
    print(f"Ingested {len(results) - len(failures)}/{len(results)} PDFs; manifest -> {STAGING_MANIFEST}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
