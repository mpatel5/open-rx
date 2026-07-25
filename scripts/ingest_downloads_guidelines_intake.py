#!/usr/bin/env python3
"""Ingest mapped Downloads/guidelines intake PDFs into governed evidence packages."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from backend.paths import PROJECT_ROOT
from backend.services.evidence.acquisition.guideline_ingest import IngestStatus, ingest_guideline_pdf

MAPPING_REPORT = PROJECT_ROOT / "data" / "mappings" / "guideline_downloads_intake_mapping_report.json"
INGEST_REPORT = PROJECT_ROOT / "data" / "mappings" / "guideline_downloads_intake_ingest_report.json"
MANIFEST_PATH = PROJECT_ROOT / "data" / "mappings" / "manual_guideline_import_manifest.json"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _target_org(entry: dict) -> str:
    parts = entry["target_path"].split("/")
    if len(parts) >= 3:
        return parts[2]
    return entry["organization"]


def write_sidecar(entry: dict) -> None:
    raw = PROJECT_ROOT / entry["target_path"]
    sidecar = {
        "title": entry["title"],
        "organization": entry["organization"].upper(),
        "organization_id": _target_org(entry),
        "clinical_domain": entry["clinical_domain"],
        "publication_year": entry.get("publication_year"),
        "version": str(entry["publication_year"]) if entry.get("publication_year") else None,
        "acquisition_method": "manual_guideline_ingest",
        "source_url": f"doi:{entry['doi']}" if entry.get("doi") else None,
    }
    (raw.parent / "ingest.sidecar.json").write_text(
        json.dumps(sidecar, indent=2) + "\n",
        encoding="utf-8",
    )


def ingest_mapped(*, force: bool = False) -> dict:
    mapping = json.loads(MAPPING_REPORT.read_text(encoding="utf-8"))
    entries = [e for e in mapping["entries"] if e["mapping_outcome"] == "mapped_current"]
    outcomes = []
    for entry in entries:
        raw = PROJECT_ROOT / entry["target_path"]
        write_sidecar(entry)
        outcome = ingest_guideline_pdf(raw, force=force)
        outcomes.append(
            {
                "canonical_slug": entry["canonical_slug"],
                "target_path": entry["target_path"],
                "evidence_package_path": entry["evidence_package_path"],
                "status": outcome.status.value,
                "message": outcome.message,
                "document_hash": outcome.document_hash,
            }
        )

    summary = {
        "total": len(outcomes),
        "created": sum(1 for o in outcomes if o["status"] == IngestStatus.CREATED.value),
        "unchanged": sum(1 for o in outcomes if o["status"] == IngestStatus.UNCHANGED.value),
        "failed": sum(1 for o in outcomes if o["status"] == IngestStatus.FAILED.value),
        "conflict": sum(1 for o in outcomes if o["status"] == IngestStatus.CONFLICT.value),
    }
    report = {
        "generated_at": utc_now_iso(),
        "source_mapping_report": str(MAPPING_REPORT.relative_to(PROJECT_ROOT)),
        "summary": summary,
        "entries": outcomes,
    }
    INGEST_REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    ingested_sha = {o["document_hash"] for o in outcomes if o["status"] in {"created", "unchanged"}}
    for entry in manifest.get("entries", []):
        if entry.get("sha256") in ingested_sha and entry.get("status") == "mapped":
            entry["status"] = "ingested"
            entry["ingested_at"] = utc_now_iso()
    manifest["generated_at"] = utc_now_iso()
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest mapped guideline intake PDFs")
    parser.add_argument("--force", action="store_true", help="Overwrite existing evidence packages")
    parser.add_argument("--json", action="store_true", help="Print ingest report JSON")
    args = parser.parse_args(argv)

    report = ingest_mapped(force=args.force)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        summary = report["summary"]
        print(
            f"ingested mapped guidelines: created={summary['created']} "
            f"unchanged={summary['unchanged']} failed={summary['failed']} "
            f"conflict={summary['conflict']}"
        )
        print(f"report: {INGEST_REPORT.relative_to(PROJECT_ROOT)}")
    if summary["failed"] or summary["conflict"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
