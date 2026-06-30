#!/usr/bin/env python3
"""Ingest ClinicalKey Drug Class Overview PDFs into OpenRx curated rule staging."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from backend.paths import REFERENCE_DATA_DIR
from backend.services.reference.class_overview_parser import parse_class_overview_pdf

DEFAULT_PDF_DIR = Path.home() / "Desktop" / "Drug Class Overviews"
OUTPUT_DIR = REFERENCE_DATA_DIR / "class_overviews"
CLASSES_DIR = OUTPUT_DIR / "classes"
CONSOLIDATED_INTERACTIONS = OUTPUT_DIR / "class_overview_interactions.json"
CONSOLIDATED_THERAPEUTIC = OUTPUT_DIR / "class_overview_therapeutic_use.json"
CONSOLIDATED_SAFETY = OUTPUT_DIR / "class_overview_safety.json"
CONSOLIDATED_ADVERSE = OUTPUT_DIR / "class_overview_adverse_reactions.json"
CONSOLIDATED_REFERENCES = OUTPUT_DIR / "class_overview_references.json"


def _manifest_pdf_source_dir(pdf_dir: Path) -> str:
    resolved = pdf_dir.expanduser().resolve()
    try:
        relative = resolved.relative_to(Path.home().resolve())
        return f"~/{relative}"
    except ValueError:
        return str(resolved)


def _merge_existing_interactions(parsed: dict, existing_path: Path) -> dict:
    if not existing_path.exists():
        return parsed
    try:
        existing = json.loads(existing_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return parsed
    from backend.services.safety.class_overview_interaction_loader import is_boilerplate_text

    prior = {
        rule["rule_id"]: rule
        for rule in existing.get("interaction_rules") or []
    }
    for rule in parsed.get("interaction_rules") or []:
        old = prior.get(rule["rule_id"])
        if not old:
            continue
        status = (old.get("validation") or {}).get("status")
        if status == "validated":
            for key in ("clinical_effect", "management", "mechanism", "severity", "severity_lexicomp", "validation"):
                if old.get(key) is not None:
                    rule[key] = old[key]
            continue
        if status in {"paraphrased_pending_lexicomp", "public_source_verified"}:
            for key in ("clinical_effect", "management", "mechanism", "severity", "severity_lexicomp", "validation"):
                old_value = old.get(key)
                if old_value is None:
                    continue
                if key in {"clinical_effect", "management", "mechanism"} and is_boilerplate_text(str(old_value)):
                    continue
                rule[key] = old_value
    return parsed


def _merge_existing_topic_paraphrases(parsed: dict, existing_path: Path) -> dict:
    """Preserve non-boilerplate paraphrased_summary on safety/adverse topics across re-ingest."""
    if not existing_path.exists():
        return parsed
    try:
        existing = json.loads(existing_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return parsed
    from backend.services.safety.class_overview_interaction_loader import is_boilerplate_text

    def merge_topics(parsed_topics: list[dict], existing_topics: list[dict]) -> None:
        prior = {(topic.get("topic") or ""): topic for topic in existing_topics}
        for topic in parsed_topics:
            old = prior.get(topic.get("topic") or "")
            if not old:
                continue
            old_para = (old.get("paraphrased_summary") or "").strip()
            if old_para and not is_boilerplate_text(old_para):
                topic["paraphrased_summary"] = old_para

    safety = parsed.get("safety_issues") or {}
    existing_safety = existing.get("safety_issues") or {}
    if safety.get("topics"):
        merge_topics(safety["topics"], existing_safety.get("topics") or [])

    adverse = parsed.get("adverse_reactions") or {}
    existing_adverse = existing.get("adverse_reactions") or {}
    if adverse.get("topics"):
        merge_topics(adverse["topics"], existing_adverse.get("topics") or [])

    return parsed


def _build_consolidated_interactions(class_files: list[Path]) -> dict:
    from backend.services.safety.class_overview_interaction_loader import load_class_overview_interaction_pairs

    # Re-read class files first so consolidated JSON mirrors filtered per-class rules.
    _ = class_files
    rules = list(load_class_overview_interaction_pairs())

    return {
        "catalog_version": 2,
        "documentation": (
            "Interaction rules from ClinicalKey Drug Class Overview PDFs. "
            "Re-run scripts/ingest_class_overview_pdfs.py after adding PDFs on Desktop."
        ),
        "title": "Class overview interaction rules",
        "source_type": "static",
        "evidence_defaults": {
            "source": "ClinicalKey class overview (draft ingest)",
            "source_type": "curated",
            "reference_url": "https://dailymed.nlm.nih.gov/",
            "citation": "Draft rule from ClinicalKey class overview ingest.",
            "last_reviewed": str(date.today()),
            "evidence_level": "consensus",
        },
        "pairs": rules,
    }


def _build_consolidated_therapeutic(class_files: list[Path]) -> dict:
    entries: list[dict] = []
    for path in sorted(class_files):
        payload = json.loads(path.read_text(encoding="utf-8"))
        tu = payload.get("therapeutic_use") or {}
        entries.append({
            "class_id": payload["class_id"],
            "display_name": payload.get("display_name"),
            "class_ingredient_keywords": payload.get("class_ingredient_keywords") or [],
            "class_rxclass_keywords": payload.get("class_rxclass_keywords") or [],
            "legends": tu.get("legends") or [],
            "dosing_adjustment_flags": tu.get("dosing_adjustment_flags") or [],
            "off_label_entries": tu.get("off_label_entries") or [],
            "narrative": tu.get("narrative") or "",
            "summary": payload.get("summary") or "",
            "pharmacology_excerpt": (payload.get("pharmacology") or {}).get("excerpt") or "",
        })
    return {
        "catalog_version": 1,
        "documentation": "Therapeutic use, off-label flags, and dosing adjustment signals from class overviews.",
        "title": "Class overview therapeutic use",
        "source_type": "static",
        "evidence_defaults": {
            "source": "ClinicalKey class overview (paraphrased draft)",
            "source_type": "curated",
            "reference_url": "https://dailymed.nlm.nih.gov/",
            "citation": "Therapeutic use table from ClinicalKey class overview; validate in Lexicomp.",
            "last_reviewed": str(date.today()),
            "evidence_level": "consensus",
        },
        "entries": entries,
    }


def _build_consolidated_safety(class_files: list[Path]) -> dict:
    entries: list[dict] = []
    for path in sorted(class_files):
        payload = json.loads(path.read_text(encoding="utf-8"))
        safety = payload.get("safety_issues") or {}
        entries.append({
            "class_id": payload["class_id"],
            "display_name": payload.get("display_name"),
            "class_ingredient_keywords": payload.get("class_ingredient_keywords") or [],
            "class_rxclass_keywords": payload.get("class_rxclass_keywords") or [],
            "legends": safety.get("legends") or [],
            "topics": safety.get("topics") or [],
        })
    return {
        "catalog_version": 1,
        "documentation": "Safety issues and contraindication narratives from class overviews.",
        "title": "Class overview safety issues",
        "source_type": "static",
        "evidence_defaults": {
            "source": "ClinicalKey class overview (paraphrased draft)",
            "source_type": "curated",
            "reference_url": "https://dailymed.nlm.nih.gov/",
            "citation": "Safety issue from ClinicalKey class overview; validate in Lexicomp.",
            "last_reviewed": str(date.today()),
            "evidence_level": "consensus",
        },
        "entries": entries,
    }


def _build_consolidated_adverse(class_files: list[Path]) -> dict:
    entries: list[dict] = []
    for path in sorted(class_files):
        payload = json.loads(path.read_text(encoding="utf-8"))
        adverse = payload.get("adverse_reactions") or {}
        entries.append({
            "class_id": payload["class_id"],
            "display_name": payload.get("display_name"),
            "topics": adverse.get("topics") or [],
        })
    return {
        "catalog_version": 1,
        "documentation": "Adverse reaction topic summaries from class overviews.",
        "title": "Class overview adverse reactions",
        "source_type": "static",
        "entries": entries,
    }


def _build_consolidated_references(class_files: list[Path]) -> dict:
    entries: list[dict] = []
    for path in sorted(class_files):
        payload = json.loads(path.read_text(encoding="utf-8"))
        entries.append({
            "class_id": payload["class_id"],
            "display_name": payload.get("display_name"),
            "references": payload.get("references") or [],
        })
    return {
        "catalog_version": 1,
        "documentation": "Reference citations extracted from class overview PDFs.",
        "title": "Class overview references",
        "source_type": "static",
        "entries": entries,
    }


def ingest_folder(pdf_dir: Path, *, dry_run: bool = False) -> dict:
    pdf_dir = pdf_dir.expanduser()
    if not pdf_dir.is_dir():
        raise FileNotFoundError(f"PDF folder not found: {pdf_dir}")

    pdfs = sorted(pdf_dir.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError(f"No PDF files in {pdf_dir}")

    if not dry_run:
        CLASSES_DIR.mkdir(parents=True, exist_ok=True)

    manifest_entries = []
    totals = {
        "interaction_rules": 0,
        "off_label_entries": 0,
        "dosing_adjustment_flags": 0,
        "adverse_reaction_topics": 0,
        "safety_topics": 0,
        "references": 0,
    }
    errors: list[str] = []

    for pdf_path in pdfs:
        try:
            parsed = parse_class_overview_pdf(pdf_path)
            out_path = CLASSES_DIR / f"{parsed['class_id']}.json"
            if not dry_run:
                parsed = _merge_existing_interactions(parsed, out_path)
                parsed = _merge_existing_topic_paraphrases(parsed, out_path)
                out_path.write_text(
                    json.dumps(parsed, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
            counts = parsed.get("counts") or {}
            for key in totals:
                totals[key] += counts.get(key, 0)
            manifest_entries.append({
                "class_id": parsed["class_id"],
                "display_name": parsed["display_name"],
                "source_pdf": parsed["source_pdf"],
                "class_file": f"classes/{parsed['class_id']}.json",
                "counts": counts,
                "status": "ingested",
            })
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{pdf_path.name}: {exc}")

    manifest = {
        "manifest_version": 2,
        "documentation": "Full ingest of ClinicalKey Drug Class Overview PDFs (all major sections).",
        "pdf_source_dir": _manifest_pdf_source_dir(pdf_dir),
        "ingested_at": str(date.today()),
        "class_count": len(manifest_entries),
        "totals": totals,
        "classes": manifest_entries,
        "errors": errors,
    }

    if not dry_run:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        class_files = list(CLASSES_DIR.glob("*.json"))
        CONSOLIDATED_INTERACTIONS.write_text(
            json.dumps(_build_consolidated_interactions(class_files), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        CONSOLIDATED_THERAPEUTIC.write_text(
            json.dumps(_build_consolidated_therapeutic(class_files), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        CONSOLIDATED_SAFETY.write_text(
            json.dumps(_build_consolidated_safety(class_files), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        CONSOLIDATED_ADVERSE.write_text(
            json.dumps(_build_consolidated_adverse(class_files), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        CONSOLIDATED_REFERENCES.write_text(
            json.dumps(_build_consolidated_references(class_files), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        try:
            from backend.services.reference.class_overview_rule_builder import (
                build_contraindication_catalog,
                build_deprescribing_catalog,
                build_dosing_catalog,
            )

            contra_path = REFERENCE_DATA_DIR / "contraindications" / "critical_contraindication_rules.json"
            dep_path = REFERENCE_DATA_DIR / "deprescribing" / "deprescribing_rules.json"
            dosing_path = OUTPUT_DIR / "class_overview_dosing_rules.json"
            seed_contra = json.loads(contra_path.read_text(encoding="utf-8")) if contra_path.exists() else {}
            seed_dep = json.loads(dep_path.read_text(encoding="utf-8")) if dep_path.exists() else {}
            contra_catalog = build_contraindication_catalog(class_files, seed_catalog=seed_contra)
            dosing_catalog = build_dosing_catalog(class_files)
            dep_catalog = build_deprescribing_catalog(class_files, seed_catalog=seed_dep)
            contra_path.write_text(json.dumps(contra_catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            dosing_path.write_text(json.dumps(dosing_catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            dep_path.write_text(json.dumps(dep_catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"build_class_overview_rules: {exc}")

    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdf-dir",
        type=Path,
        default=DEFAULT_PDF_DIR,
        help=f"Folder containing ClinicalKey PDFs (default: {DEFAULT_PDF_DIR})",
    )
    parser.add_argument("--dry-run", action="store_true", help="Parse only; do not write files")
    args = parser.parse_args()

    try:
        manifest = ingest_folder(args.pdf_dir, dry_run=args.dry_run)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1

    print(f"Classes ingested: {manifest['class_count']}")
    for key, value in manifest["totals"].items():
        print(f"  {key}: {value}")
    if manifest["errors"]:
        print(f"Errors: {len(manifest['errors'])}")
        for item in manifest["errors"]:
            print(f"  - {item}")
    if not args.dry_run:
        print(f"Wrote: {OUTPUT_DIR}/manifest.json")
        print(f"Wrote: {CONSOLIDATED_INTERACTIONS.name}")
        print(f"Wrote: {CONSOLIDATED_THERAPEUTIC.name}")
        print(f"Wrote: {CONSOLIDATED_SAFETY.name}")
        print(f"Wrote: {CONSOLIDATED_ADVERSE.name}")
        print(f"Wrote: {CONSOLIDATED_REFERENCES.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
