#!/usr/bin/env python3
"""Regenerate OpenRx rule catalogs from ingested class overview JSON."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from backend.paths import REFERENCE_DATA_DIR
from backend.services.reference.class_overview_rule_builder import (
    build_contraindication_catalog,
    build_deprescribing_catalog,
    build_dosing_catalog,
    load_class_files,
)

REFERENCE_DIR = REFERENCE_DATA_DIR
CLASS_OVERVIEWS_DIR = REFERENCE_DIR / "class_overviews"
CONTRA_PATH = REFERENCE_DIR / "contraindications" / "critical_contraindication_rules.json"
DEPRESCRIBING_PATH = REFERENCE_DIR / "deprescribing" / "deprescribing_rules.json"
DOSING_PATH = CLASS_OVERVIEWS_DIR / "class_overview_dosing_rules.json"
MANIFEST_PATH = CLASS_OVERVIEWS_DIR / "manifest.json"


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def rebuild_interaction_consolidated(class_files: list[Path]) -> dict:
    from scripts.ingest_class_overview_pdfs import _build_consolidated_interactions

    return _build_consolidated_interactions(class_files)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-interactions",
        action="store_true",
        help="Do not rebuild class_overview_interactions.json",
    )
    args = parser.parse_args()

    class_files = load_class_files()
    if not class_files:
        print(f"No class overview files in {CLASS_OVERVIEWS_DIR}", file=sys.stderr)
        return 1

    seed_contra = _read_json(CONTRA_PATH) if CONTRA_PATH.exists() else {}
    contra_catalog = build_contraindication_catalog(class_files, seed_catalog=seed_contra)
    _write_json(CONTRA_PATH, contra_catalog)

    dosing_catalog = build_dosing_catalog(class_files)
    _write_json(DOSING_PATH, dosing_catalog)

    seed_deprescribing = _read_json(DEPRESCRIBING_PATH) if DEPRESCRIBING_PATH.exists() else {}
    deprescribing_catalog = build_deprescribing_catalog(class_files, seed_catalog=seed_deprescribing)
    _write_json(DEPRESCRIBING_PATH, deprescribing_catalog)

    interaction_count = None
    if not args.skip_interactions:
        interactions = rebuild_interaction_consolidated(class_files)
        interaction_path = CLASS_OVERVIEWS_DIR / "class_overview_interactions.json"
        _write_json(interaction_path, interactions)
        interaction_count = len(interactions.get("pairs") or [])

    if MANIFEST_PATH.exists():
        manifest = _read_json(MANIFEST_PATH)
        manifest["rules_built_at"] = str(date.today())
        manifest["rule_catalog_counts"] = {
            "contraindications": len(contra_catalog.get("rules") or []),
            "class_overview_generated_contraindications": contra_catalog.get(
                "generated_from_class_overviews", 0
            ),
            "dosing_adjustment_rules": len(dosing_catalog.get("rules") or []),
            "deprescribing_rules": len(deprescribing_catalog.get("rules") or []),
            "interaction_pairs": interaction_count,
        }
        _write_json(MANIFEST_PATH, manifest)

    print(f"Classes processed: {len(class_files)}")
    print(f"  contraindication rules: {len(contra_catalog.get('rules') or [])}")
    print(f"    from class overviews: {contra_catalog.get('generated_from_class_overviews', 0)}")
    print(f"  dosing adjustment rules: {len(dosing_catalog.get('rules') or [])}")
    print(f"  deprescribing rules: {len(deprescribing_catalog.get('rules') or [])}")
    if interaction_count is not None:
        print(f"  interaction pairs: {interaction_count}")
    print(f"Wrote {CONTRA_PATH.name}, {DOSING_PATH.name}, {DEPRESCRIBING_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
