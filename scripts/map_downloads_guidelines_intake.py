#!/usr/bin/env python3
"""Map guideline PDFs from ~/Downloads/guidelines into governed Guidelines/ intake."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT

DEFAULT_SOURCE_ROOT = Path.home() / "Downloads" / "guidelines"
OVERRIDES_PATH = PROJECT_ROOT / "data" / "mappings" / "guideline_downloads_intake_overrides.json"
MANIFEST_PATH = PROJECT_ROOT / "data" / "mappings" / "manual_guideline_import_manifest.json"
REPORT_PATH = PROJECT_ROOT / "data" / "mappings" / "guideline_downloads_intake_mapping_report.json"
GUIDELINES_ROOT = PROJECT_ROOT / "Guidelines"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def article_id_from_filename(name: str) -> str | None:
    stem = Path(name).stem.lower()
    match = re.match(r"^(ci[a-z]{3}\d+)", stem)
    if match:
        return match.group(1)
    if re.fullmatch(r"\d+-\d+-\d+", stem):
        return stem
    return None


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def intake_hash_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for source in GUIDELINES_ROOT.rglob("source.pdf"):
        index[sha256_file(source)] = str(source.relative_to(PROJECT_ROOT))
    return index


def evidence_package_path(domain: str, org: str, slug: str) -> str:
    return f"data/evidence/{domain}/{org}/{slug}"


def target_path(domain: str, org: str, slug: str) -> str:
    return f"Guidelines/{domain}/{org}/{slug}/source.pdf"


def build_entry(
    *,
    source_path: Path,
    sha256: str,
    override: dict[str, Any],
    mapping_outcome: str,
) -> dict[str, Any]:
    domain = override["clinical_domain"]
    org = override.get("target_org", override["organization"])
    slug = override["canonical_slug"]
    destination = target_path(domain, org, slug)
    return {
        "source_filename": source_path.name,
        "original_path": str(source_path),
        "sha256": sha256,
        "title": override["title"],
        "organization": override["organization"],
        "publication_year": override.get("publication_year"),
        "clinical_domain": domain,
        "guideline_status": override["guideline_status"],
        "canonical_slug": slug,
        "target_path": destination,
        "destination_path": destination,
        "evidence_package_path": evidence_package_path(domain, org, slug),
        "article_id": override.get("article_id") or article_id_from_filename(source_path.name),
        "doi": override.get("doi"),
        "duplicate_of": override.get("duplicate_of"),
        "superseded_by": override.get("superseded_by"),
        "mapping_outcome": mapping_outcome,
        "migration_timestamp": utc_now_iso(),
        "status": _manifest_status(mapping_outcome),
        "notes": override.get("notes"),
    }


def _manifest_status(mapping_outcome: str) -> str:
    return {
        "mapped_current": "mapped",
        "archived_or_superseded": "archived_record",
        "already_represented": "already_represented",
        "duplicate_skip": "duplicate_skip",
        "manual_review": "manual_review",
    }[mapping_outcome]


def discover_candidates(source_root: Path, manifest: dict[str, Any]) -> list[tuple[str, Path]]:
    known_sha = {entry["sha256"] for entry in manifest.get("entries", []) if entry.get("sha256")}
    by_hash: dict[str, Path] = {}
    for pdf in sorted(source_root.glob("*.pdf"), key=lambda p: p.name.lower()):
        digest = sha256_file(pdf)
        if digest not in by_hash:
            by_hash[digest] = pdf
    return sorted(
        [(digest, path) for digest, path in by_hash.items() if digest not in known_sha],
        key=lambda item: item[1].name.lower(),
    )


def validate_entries(entries: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    current_targets: dict[str, str] = {}
    for entry in entries:
        if entry["mapping_outcome"] != "mapped_current":
            continue
        target = entry["target_path"]
        if target in current_targets:
            errors.append(
                f"duplicate current target {target}: {current_targets[target]} and {entry['source_filename']}"
            )
        current_targets[target] = entry["source_filename"]
        dest = PROJECT_ROOT / target
        if dest.exists():
            existing_sha = sha256_file(dest)
            if existing_sha != entry["sha256"]:
                errors.append(
                    f"target exists with different hash: {target} ({entry['source_filename']})"
                )
    return errors


def summarize(entries: list[dict[str, Any]]) -> dict[str, int]:
    counts = {
        "unique_candidates": len(entries),
        "mapped_as_current": 0,
        "archived_or_superseded": 0,
        "already_represented": 0,
        "manual_review": 0,
        "duplicate_skip": 0,
        "duplicate_hashes_copied": 0,
        "evidence_packages_created": 0,
    }
    for entry in entries:
        outcome = entry["mapping_outcome"]
        if outcome == "mapped_current":
            counts["mapped_as_current"] += 1
        elif outcome == "archived_or_superseded":
            counts["archived_or_superseded"] += 1
        elif outcome == "already_represented":
            counts["already_represented"] += 1
        elif outcome == "manual_review":
            counts["manual_review"] += 1
        elif outcome == "duplicate_skip":
            counts["duplicate_skip"] += 1
    return counts


def apply_mapping(*, execute: bool) -> dict[str, Any]:
    overrides = load_json(OVERRIDES_PATH)
    manifest = load_json(MANIFEST_PATH)
    intake_hashes = intake_hash_index()
    candidates = discover_candidates(DEFAULT_SOURCE_ROOT, manifest)

    entries: list[dict[str, Any]] = []
    copied = 0
    for digest, source_path in candidates:
        if digest not in overrides:
            raise KeyError(f"missing curated override for {source_path.name} ({digest})")
        override = overrides[digest]
        mapping_outcome = override["mapping_outcome"]
        if digest in intake_hashes and mapping_outcome == "mapped_current":
            mapping_outcome = "already_represented"
            prior_notes = override.get("notes") or ""
            override = {
                **override,
                "notes": f"{prior_notes} Already present at {intake_hashes[digest]}.".strip(),
            }
        entry = build_entry(
            source_path=source_path,
            sha256=digest,
            override=override,
            mapping_outcome=mapping_outcome,
        )
        if mapping_outcome == "mapped_current" and execute:
            destination = PROJECT_ROOT / entry["target_path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, destination)
            copied += 1
        entries.append(entry)

    errors = validate_entries(entries)
    if errors:
        raise RuntimeError("mapping validation failed:\n- " + "\n- ".join(errors))

    summary = summarize(entries)
    report = {
        "generated_at": utc_now_iso(),
        "source_root": str(DEFAULT_SOURCE_ROOT),
        "execute": execute,
        "summary": summary,
        "entries": entries,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if execute:
        manifest_entries = manifest.setdefault("entries", [])
        existing_sha = {entry.get("sha256") for entry in manifest_entries}
        for entry in entries:
            if entry["sha256"] in existing_sha:
                continue
            manifest_entries.append(entry)
            existing_sha.add(entry["sha256"])
        manifest["generated_at"] = utc_now_iso()
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    report["summary"]["files_copied_to_intake"] = copied
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Map Downloads/guidelines PDFs into governed intake")
    parser.add_argument("--execute", action="store_true", help="Copy mapped PDFs and update manifest")
    parser.add_argument("--json", action="store_true", help="Print report JSON")
    args = parser.parse_args(argv)

    report = apply_mapping(execute=args.execute)
    summary = report["summary"]
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            "Guideline intake mapping report:\n"
            f"  unique candidates: {summary['unique_candidates']}\n"
            f"  mapped as current: {summary['mapped_as_current']}\n"
            f"  archived or superseded: {summary['archived_or_superseded']}\n"
            f"  already represented: {summary['already_represented']}\n"
            f"  requiring manual review: {summary['manual_review']}\n"
            f"  duplicate skip: {summary['duplicate_skip']}\n"
            f"  duplicate hashes copied: {summary['duplicate_hashes_copied']}\n"
            f"  evidence packages created: {summary['evidence_packages_created']}\n"
            f"  files copied to intake: {summary.get('files_copied_to_intake', 0)}"
        )
        print(f"\nReport written to {REPORT_PATH.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
