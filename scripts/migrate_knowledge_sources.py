#!/usr/bin/env python3
"""Migrate clinical evidence to sourceId references and build Knowledge Source Registry."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.services.evidence.knowledge_source_registry import (
    build_knowledge_source_registry,
    normalize_evidence_source_id,
    save_registry,
)
from backend.services.evidence.guideline_registry import infer_source_id

REPO_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_ROOT = REPO_ROOT / "data" / "knowledge_snapshots" / "snapshots"
REPORT_PATH = REPO_ROOT / "data" / "knowledge_sources" / "migration_report.md"

URL_FIELDS = (
    "originalSourceUrl",
    "original_source_url",
    "canonicalUrl",
    "canonical_url",
    "navigationUrl",
    "navigation_url",
    "url",
    "reference_url",
)

ORG_FIELDS = ("organization", "version", "documentVersion", "retrievedAt", "contentHash", "knowledgeSnapshotId", "snapshotId")


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _migrate_evidence_file(path: Path, registry: dict) -> dict[str, Any]:
    raw = _load_json(path) or {}
    title = str(raw.get("sourceTitle") or raw.get("source_title") or "")
    organization = str(raw.get("organization") or "")
    source_type = str(raw.get("sourceType") or raw.get("source_type") or "").lower()

    # Skip non-guideline DailyMed evidence — keep label URLs
    is_guideline = source_type in {"guideline", "guideline_rag", "clinical_guideline"} or infer_source_id(title=title, organization=organization)
    if not is_guideline and "beers" not in title.lower() and "stopp" not in title.lower() and "start" not in title.lower():
        return {"skipped": True, "reason": "non_guideline"}

    source_id = normalize_evidence_source_id(
        raw.get("sourceId") or raw.get("source_id"),
        title=title,
        organization=organization,
    )
    if not source_id:
        source_id = infer_source_id(title=title, organization=organization)

    corrections: list[str] = []
    if raw.get("sourceId") != source_id and source_id:
        corrections.append(f"sourceId {raw.get('sourceId')!r} -> {source_id!r}")

    if source_id == "stopp_start" and "geriatricscareonline.org" in str(raw.get("originalSourceUrl", "")):
        corrections.append("removed contaminated Geriatrics Care Online URL from STOPP evidence")

    out: dict[str, Any] = {}
    for key, value in raw.items():
        if key in URL_FIELDS or key in ORG_FIELDS:
            continue
        out[key] = value

    if source_id:
        out["sourceId"] = source_id

    removed_urls = {key: raw[key] for key in URL_FIELDS if raw.get(key)}
    return {
        "skipped": False,
        "source_id": source_id,
        "corrections": corrections,
        "removed_urls": removed_urls,
        "migrated": out,
        "resolved": source_id in registry,
    }


def migrate_snapshot_evidence(registry: dict) -> dict[str, Any]:
    migrated_files = 0
    skipped_files = 0
    orphaned: list[str] = []
    url_corrections: list[str] = []
    source_id_mappings: list[str] = []

    for path in sorted(SNAPSHOT_ROOT.glob("*/evidence/*.json")):
        result = _migrate_evidence_file(path, registry)
        if result.get("skipped"):
            skipped_files += 1
            continue

        migrated_files += 1
        if result.get("corrections"):
            source_id_mappings.extend(
                f"{path.relative_to(REPO_ROOT)}: {note}" for note in result["corrections"]
            )
        if result.get("removed_urls"):
            url_corrections.append(f"{path.relative_to(REPO_ROOT)}: removed {result['removed_urls']}")
        if result.get("source_id") and not result.get("resolved"):
            orphaned.append(f"{path.relative_to(REPO_ROOT)} -> {result['source_id']}")

        path.write_text(json.dumps(result["migrated"], indent=2) + "\n", encoding="utf-8")

    return {
        "migrated_files": migrated_files,
        "skipped_files": skipped_files,
        "orphaned_evidence": orphaned,
        "url_corrections": url_corrections,
        "source_id_mappings": source_id_mappings,
    }


def _build_beers_meta(registry: dict) -> str | None:
    package = REPO_ROOT / "data" / "evidence" / "medication_safety" / "ags" / "beers_criteria_2023"
    package.mkdir(parents=True, exist_ok=True)
    meta_path = package / "meta.json"
    source = registry.get("ags_beers_2023")

    from backend.services.evidence.publication_url import (
        extract_official_publication_from_pdf,
        resolve_pdf_path,
    )

    pdf_path = resolve_pdf_path("Guidelines/medication_safety/ags/beers_criteria_2023/source.pdf", REPO_ROOT)
    publication_url, _doi = extract_official_publication_from_pdf(pdf_path)

    meta = {
        "organization": "American Geriatrics Society",
        "organization_id": "ags",
        "guideline_id": "ags_beers_2023",
        "title": "AGS Beers Criteria",
        "version": "2023",
        "published_date": "",
        "acquisition": {
            "tier": 6,
            "method": "manual_upload",
            "acquired_at": (source.retrievedAt if source else None) or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "source_filename": "source.pdf",
        },
        "files": {"source": "source.pdf", "meta": "meta.json"},
        "original_raw_path": "Guidelines/medication_safety/ags/beers_criteria_2023/source.pdf",
    }
    if publication_url:
        meta["acquisition"]["source_url"] = publication_url
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return str(meta_path.relative_to(REPO_ROOT))


def write_migration_report(
    registry: dict,
    migration: dict[str, Any],
    correction_notes: list[str],
    beers_meta: str | None,
) -> None:
    lines = [
        "# Knowledge Source Migration Report",
        "",
        f"Generated: {datetime.now(timezone.utc).replace(microsecond=0).isoformat()}",
        "",
        "## Summary",
        "",
        f"- Knowledge sources in registry: **{len(registry)}**",
        f"- Snapshot evidence files migrated: **{migration['migrated_files']}**",
        f"- Snapshot evidence files skipped (non-guideline): **{migration['skipped_files']}**",
        f"- Orphaned evidence (sourceId not in registry): **{len(migration['orphaned_evidence'])}**",
        "",
        "## Sources migrated",
        "",
        "| sourceId | Organization | Guideline | originalSourceUrl | navigationUrl | status |",
        "|---|---|---|---|---|---|",
    ]

    for source_id, source in sorted(registry.items()):
        lines.append(
            f"| `{source_id}` | {source.organization[:30]} | {source.guideline[:40]} | "
            f"{(source.originalSourceUrl or '—')[:50]} | {(source.navigationUrl or '—')[:40]} | {source.status} |"
        )

    lines.extend(["", "## sourceId mappings", ""])
    if migration["source_id_mappings"]:
        lines.extend(f"- {item}" for item in migration["source_id_mappings"])
    else:
        lines.append("- None")

    lines.extend(["", "## URL corrections", ""])
    if migration["url_corrections"]:
        for item in migration["url_corrections"][:30]:
            lines.append(f"- {item}")
        if len(migration["url_corrections"]) > 30:
            lines.append(f"- ... and {len(migration['url_corrections']) - 30} more")
    else:
        lines.append("- None")

    lines.extend(["", "## Registry-level corrections", ""])
    if correction_notes:
        lines.extend(f"- {note}" for note in correction_notes)
    else:
        lines.append("- None")

    lines.extend(["", "## Orphaned evidence", ""])
    if migration["orphaned_evidence"]:
        lines.extend(f"- `{item}`" for item in migration["orphaned_evidence"])
    else:
        lines.append("- None")

    lines.extend(["", "## Manual review items", ""])
    manual = [
        item for item in correction_notes
        if "patient page" in item or "manual" in item.lower()
    ]
    if beers_meta:
        lines.append(f"- Created governed Beers meta: `{beers_meta}`")
    if manual:
        lines.extend(f"- {item}" for item in manual)
    else:
        lines.append("- None identified")

    lines.extend(["", "## Duplicate sourceIds", "", "- None (registry enforces unique sourceId keys)", ""])

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    registry = build_knowledge_source_registry()
    from backend.services.evidence.knowledge_source_registry import _apply_canonical_corrections

    correction_notes = _apply_canonical_corrections(registry)
    beers_meta = _build_beers_meta(registry)
    if beers_meta:
        registry = build_knowledge_source_registry()
        correction_notes = _apply_canonical_corrections(registry)
    registry_path = save_registry(registry)
    frontend_registry = REPO_ROOT / "frontend" / "src" / "data" / "knowledgeSources.json"
    frontend_registry.parent.mkdir(parents=True, exist_ok=True)
    frontend_registry.write_text(registry_path.read_text(encoding="utf-8"), encoding="utf-8")
    migration = migrate_snapshot_evidence(registry)
    write_migration_report(registry, migration, correction_notes, beers_meta)

    print(f"Wrote registry: {registry_path.relative_to(REPO_ROOT)} ({len(registry)} sources)")
    print(f"Wrote report: {REPORT_PATH.relative_to(REPO_ROOT)}")
    print(f"Migrated {migration['migrated_files']} evidence files, skipped {migration['skipped_files']}")
    print(f"Orphaned evidence: {len(migration['orphaned_evidence'])}")


if __name__ == "__main__":
    main()
