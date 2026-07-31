#!/usr/bin/env python3
"""Audit original source URLs across governed knowledge snapshot evidence."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from backend.services.evidence.evidence_provenance import normalize_evidence_provenance
from backend.services.evidence.guideline_registry import guideline_navigation_url

REPO_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_ROOT = REPO_ROOT / "data" / "knowledge_snapshots" / "snapshots"
OUTPUT = REPO_ROOT / "data" / "audits" / "original_source_urls.csv"


def audit_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in sorted(SNAPSHOT_ROOT.glob("*/evidence/*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        provenance = normalize_evidence_provenance(raw)
        title = str(provenance.get("sourceTitle") or provenance.get("source_title") or "")
        org = str(provenance.get("organization") or "")
        source_id = str(provenance.get("sourceId") or "")
        explicit = provenance.get("originalSourceUrl")
        navigation = guideline_navigation_url(
            source_id or None,
            title=title,
            organization=org,
        )
        rows.append(
            {
                "snapshot": path.parts[-3],
                "evidence_id": provenance.get("id") or path.stem,
                "source_id": source_id,
                "source_title": title,
                "organization": org,
                "navigation_url": str(navigation or ""),
                "original_source_url": str(explicit or ""),
                "explicit_original_source_url": "yes" if explicit else "no",
                "has_legacy_canonical_url": "yes" if raw.get("canonicalUrl") else "no",
                "status": "ok" if explicit else "missing",
                "file": str(path.relative_to(REPO_ROOT)),
            }
        )
    return rows


def main() -> None:
    rows = audit_rows()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    missing = [row for row in rows if row["status"] == "missing"]
    explicit = [row for row in rows if row["explicit_original_source_url"] == "yes"]
    legacy = [row for row in rows if row["has_legacy_canonical_url"] == "yes"]
    print(f"Wrote {len(rows)} rows to {OUTPUT.relative_to(REPO_ROOT)}")
    print(f"Explicit originalSourceUrl: {len(explicit)}")
    print(f"Missing original source URL: {len(missing)}")
    print(f"Files still containing legacy canonicalUrl: {len(legacy)}")


if __name__ == "__main__":
    main()
