#!/usr/bin/env python3
"""Audit Knowledge Source Registry and sourceId-based evidence provenance.

Read-only: does not modify any knowledge records.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from backend.services.evidence.evidence_provenance import normalize_evidence_record
from backend.services.evidence.knowledge_source_registry import load_registry
from backend.services.evidence.publication_url import (
    extract_official_publication_from_pdf,
    resolve_pdf_path,
)
from backend.services.evidence.guideline_registry import infer_source_id

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_ROOT = REPO_ROOT / "data" / "evidence"
SNAPSHOT_ROOT = REPO_ROOT / "data" / "knowledge_snapshots" / "snapshots"
OUTPUT_CSV = REPO_ROOT / "data" / "audits" / "guideline_provenance_audit.csv"
OUTPUT_ISSUES = REPO_ROOT / "data" / "audits" / "guideline_provenance_issues.csv"

GUIDELINE_SOURCE_TYPES = {"guideline", "guideline_rag", "clinical_guideline"}
META_FILENAMES = ("meta.json", "metadata.json")
EMBEDDED_URL_FIELDS = (
    "originalSourceUrl",
    "original_source_url",
    "canonicalUrl",
    "canonical_url",
    "navigationUrl",
    "navigation_url",
)


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _normalize_url(url: str | None) -> str:
    if not url:
        return ""
    value = str(url).strip().rstrip("/")
    if value.lower().startswith("doi:"):
        return value.lower()
    if "doi.org/" in value.lower():
        return "doi:" + value.lower().split("doi.org/", 1)[1]
    return value


def _urls_match(a: str | None, b: str | None) -> bool:
    left = _normalize_url(a)
    right = _normalize_url(b)
    if not left or not right:
        return False
    return left == right


def _is_guideline_evidence(record: dict[str, Any]) -> bool:
    source_type = str(record.get("sourceType") or record.get("source_type") or "").lower()
    if source_type in GUIDELINE_SOURCE_TYPES:
        return True
    title = str(record.get("sourceTitle") or record.get("source_title") or "")
    org = str(record.get("organization") or "")
    context = f"{title} {org}".lower()
    return infer_source_id(title=title, organization=org) is not None and "dailymed" not in context


def _pdf_publication_url(source: Any) -> str:
    pdf_path = resolve_pdf_path(source.localPdf, REPO_ROOT)
    original_url, _doi = extract_official_publication_from_pdf(pdf_path)
    return original_url or ""


def _expected_navigation(source: Any) -> bool:
    return source.status in {"registry_navigation", "governed", "legacy"} and bool(source.navigationUrl)


def build_audit_rows() -> list[dict[str, str]]:
    registry = load_registry(refresh=True)
    referenced_source_ids: set[str] = set()
    duplicate_ids: list[str] = []
    rows: list[dict[str, str]] = []

    # Registry integrity
    seen_ids: set[str] = set()
    for source_id in registry:
        if source_id in seen_ids:
            duplicate_ids.append(source_id)
        seen_ids.add(source_id)

    # Guideline evidence in snapshots
    for evidence_path in sorted(SNAPSHOT_ROOT.glob("*/evidence/*.json")):
        raw = _load_json(evidence_path) or {}
        if not _is_guideline_evidence(raw):
            continue

        snapshot_id = evidence_path.parts[-3]
        rel_path = str(evidence_path.relative_to(REPO_ROOT))
        normalized = normalize_evidence_record(raw)
        source_id = str(normalized.get("sourceId") or "")
        embedded_urls = [field for field in EMBEDDED_URL_FIELDS if raw.get(field)]

        issues: list[str] = []
        if not source_id:
            issues.append("missing_sourceId")
        elif source_id not in registry:
            issues.append("unresolved_sourceId")
        else:
            referenced_source_ids.add(source_id)

        if embedded_urls:
            issues.append("embedded_urls_in_evidence")

        source = registry.get(source_id) if source_id else None
        pdf_url = _pdf_publication_url(source) if source else ""
        registry_url = source.originalSourceUrl if source else None

        provenance_match = "n/a"
        if source and pdf_url and registry_url:
            provenance_match = "yes" if _urls_match(pdf_url, registry_url) else "no"
        elif source and pdf_url and not registry_url:
            provenance_match = "registry_missing_url"
        elif source and registry_url and not pdf_url:
            provenance_match = "no_pdf_publication_url"
        elif source and not registry_url and not pdf_url:
            provenance_match = "both_missing"

        navigation_ok = "n/a"
        if source:
            if source.status == "registry_navigation" and not source.navigationUrl:
                navigation_ok = "missing"
                issues.append("missing_navigationUrl")
            elif source.navigationUrl:
                navigation_ok = "present"
            elif source.status == "governed":
                navigation_ok = "optional_missing"

        if registry_url and registry_url != pdf_url and pdf_url:
            issues.append("registry_differs_from_pdf")

        rows.append(
            {
                "Row Kind": "snapshot_evidence",
                "Evidence File": rel_path,
                "Snapshot ID": snapshot_id,
                "sourceId": source_id,
                "sourceId Resolves": "yes" if source else "no",
                "Embedded URL Fields": ", ".join(embedded_urls) or "",
                "Registry Status": source.status if source else "",
                "Registry originalSourceUrl": registry_url or "",
                "PDF Publication URL": pdf_url,
                "Provenance Matches PDF": provenance_match,
                "navigationUrl": (source.navigationUrl if source else "") or "",
                "Navigation Present": navigation_ok,
                "Issues": "; ".join(issues),
            }
        )

    # Governed sources without snapshot references
    for source_id, source in sorted(registry.items()):
        if source.status != "governed":
            continue
        if source_id in referenced_source_ids:
            continue
        pdf_url = _pdf_publication_url(source)
        issues: list[str] = ["governed_source_without_snapshot_evidence"]
        provenance_match = "n/a"
        if pdf_url and source.originalSourceUrl:
            provenance_match = "yes" if _urls_match(pdf_url, source.originalSourceUrl) else "no"
            if provenance_match == "no":
                issues.append("registry_differs_from_pdf")
        rows.append(
            {
                "Row Kind": "orphaned_governed_source",
                "Evidence File": "",
                "Snapshot ID": ", ".join(source.snapshotIds) if source.snapshotIds else "",
                "sourceId": source_id,
                "sourceId Resolves": "yes",
                "Embedded URL Fields": "",
                "Registry Status": source.status,
                "Registry originalSourceUrl": source.originalSourceUrl or "",
                "PDF Publication URL": pdf_url,
                "Provenance Matches PDF": provenance_match,
                "navigationUrl": source.navigationUrl or "",
                "Navigation Present": "present" if source.navigationUrl else "optional_missing",
                "Issues": "; ".join(issues),
            }
        )

    # Registry sources never referenced by evidence
    for source_id, source in sorted(registry.items()):
        if source_id in referenced_source_ids:
            continue
        if source.status == "manifest_only":
            continue
        if any(row.get("sourceId") == source_id for row in rows):
            continue
        pdf_url = _pdf_publication_url(source)
        issues: list[str] = ["unreferenced_source"]
        if source.status == "registry_navigation" and not source.navigationUrl:
            issues.append("missing_navigationUrl")
        provenance_match = "n/a"
        if pdf_url and source.originalSourceUrl:
            provenance_match = "yes" if _urls_match(pdf_url, source.originalSourceUrl) else "no"
            if provenance_match == "no":
                issues.append("registry_differs_from_pdf")

        rows.append(
            {
                "Row Kind": "unreferenced_registry_source",
                "Evidence File": "",
                "Snapshot ID": ", ".join(source.snapshotIds) if source.snapshotIds else "",
                "sourceId": source_id,
                "sourceId Resolves": "yes",
                "Embedded URL Fields": "",
                "Registry Status": source.status,
                "Registry originalSourceUrl": source.originalSourceUrl or "",
                "PDF Publication URL": pdf_url,
                "Provenance Matches PDF": provenance_match,
                "navigationUrl": source.navigationUrl or "",
                "Navigation Present": "present" if source.navigationUrl else ("missing" if source.status == "registry_navigation" else "optional_missing"),
                "Issues": "; ".join(issues),
            }
        )

    if duplicate_ids:
        rows.append(
            {
                "Row Kind": "registry_integrity",
                "Evidence File": "",
                "Snapshot ID": "",
                "sourceId": ", ".join(duplicate_ids),
                "sourceId Resolves": "n/a",
                "Embedded URL Fields": "",
                "Registry Status": "",
                "Registry originalSourceUrl": "",
                "PDF Publication URL": "",
                "Provenance Matches PDF": "n/a",
                "navigationUrl": "",
                "Navigation Present": "n/a",
                "Issues": "duplicate_sourceIds",
            }
        )

    rows.sort(key=lambda item: (item.get("Row Kind", ""), item.get("sourceId", ""), item.get("Evidence File", "")))
    return rows


def main() -> None:
    rows = build_audit_rows()
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys()) if rows else []
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    issue_rows = [row for row in rows if row.get("Issues")]
    with OUTPUT_ISSUES.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(issue_rows)

    print(f"Wrote {len(rows)} rows to {OUTPUT_CSV.relative_to(REPO_ROOT)}")
    print(f"Wrote {len(issue_rows)} issue rows to {OUTPUT_ISSUES.relative_to(REPO_ROOT)}")
    print()
    for label, predicate in [
        ("Missing sourceId in evidence", lambda r: "missing_sourceId" in r.get("Issues", "")),
        ("Unresolved sourceId", lambda r: "unresolved_sourceId" in r.get("Issues", "")),
        ("Embedded URLs still in evidence", lambda r: "embedded_urls_in_evidence" in r.get("Issues", "")),
        ("Registry differs from PDF", lambda r: "registry_differs_from_pdf" in r.get("Issues", "")),
        ("Unreferenced registry sources", lambda r: "unreferenced_source" in r.get("Issues", "")),
        ("Governed sources without snapshot evidence", lambda r: "governed_source_without_snapshot_evidence" in r.get("Issues", "")),
    ]:
        count = sum(1 for row in rows if predicate(row))
        print(f"  {label}: {count}")


if __name__ == "__main__":
    main()
