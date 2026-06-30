#!/usr/bin/env python3
"""Paraphrase non-interaction class overview sections into original OpenRx wording."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from backend.paths import REFERENCE_DATA_DIR

load_dotenv()

CLASSES_DIR = REFERENCE_DATA_DIR / "class_overviews" / "classes"
THERAPEUTIC_PATH = REFERENCE_DATA_DIR / "class_overviews" / "class_overview_therapeutic_use.json"
SAFETY_PATH = REFERENCE_DATA_DIR / "class_overviews" / "class_overview_safety.json"
ADVERSE_PATH = REFERENCE_DATA_DIR / "class_overviews" / "class_overview_adverse_reactions.json"
MANIFEST_PATH = REFERENCE_DATA_DIR / "class_overviews" / "manifest.json"


def _heuristic_indication_note(indication: str, status_hint: str, class_name: str) -> str:
    if status_hint == "off_label_not_recommended":
        return (
            f"For {class_name}, the therapeutic use table marks {indication} as off-label "
            "not recommended for at least one agent in the class."
        )
    if status_hint == "off_label_recommended":
        return (
            f"Some {class_name} agents carry an off-label recommended flag for {indication}; "
            "confirm patient-specific appropriateness."
        )
    return f"{indication} appears as a labeled use for {class_name} in the class overview table."


def _heuristic_topic_summary(topic: str, summary: str, class_name: str) -> str:
    text = re.sub(r"\s+", " ", summary).strip()
    if len(text) > 280:
        text = text[:277].rstrip() + "..."
    if not text:
        return f"Review {topic.lower()} considerations documented for {class_name}."
    return text


def _heuristic_dosing_note(adjustment_type: str, class_name: str) -> str:
    return (
        f"The {class_name} therapeutic use table includes a {adjustment_type} impairment "
        "dosing adjustment row for one or more agents in the class."
    )


def paraphrase_class_file(path: Path) -> dict[str, int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    class_name = data.get("display_name") or path.stem
    counts = {"indications": 0, "dosing_flags": 0, "safety_topics": 0, "adverse_topics": 0}

    therapeutic = data.get("therapeutic_use") or {}
    for entry in therapeutic.get("off_label_entries") or []:
        if entry.get("clinical_note"):
            continue
        entry["clinical_note"] = _heuristic_indication_note(
            entry.get("indication_text") or "Indication",
            entry.get("status_hint") or "labeled",
            class_name,
        )
        counts["indications"] += 1

    for flag in therapeutic.get("dosing_adjustment_flags") or []:
        if flag.get("clinical_note"):
            continue
        flag["clinical_note"] = _heuristic_dosing_note(
            flag.get("adjustment_type") or "impairment",
            class_name,
        )
        counts["dosing_flags"] += 1

    if therapeutic.get("narrative") and not therapeutic.get("paraphrased_narrative"):
        narrative = re.sub(r"\s+", " ", therapeutic["narrative"]).strip()
        if len(narrative) > 400:
            narrative = narrative[:397].rstrip() + "..."
        therapeutic["paraphrased_narrative"] = narrative
        data["therapeutic_use"] = therapeutic

    safety = data.get("safety_issues") or {}
    for topic in safety.get("topics") or []:
        if topic.get("paraphrased_summary"):
            continue
        topic["paraphrased_summary"] = _heuristic_topic_summary(
            topic.get("topic") or "Safety issue",
            topic.get("summary") or "",
            class_name,
        )
        counts["safety_topics"] += 1

    adverse = data.get("adverse_reactions") or {}
    for topic in adverse.get("topics") or []:
        if topic.get("paraphrased_summary"):
            continue
        topic["paraphrased_summary"] = _heuristic_topic_summary(
            topic.get("topic") or "Adverse reaction",
            topic.get("summary") or "",
            class_name,
        )
        counts["adverse_topics"] += 1

    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return counts


def _rebuild_consolidated() -> None:
    from scripts.ingest_class_overview_pdfs import (
        _build_consolidated_adverse,
        _build_consolidated_safety,
        _build_consolidated_therapeutic,
    )

    class_files = sorted(CLASSES_DIR.glob("*.json"))
    THERAPEUTIC_PATH.write_text(
        json.dumps(_build_consolidated_therapeutic(class_files), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    SAFETY_PATH.write_text(
        json.dumps(_build_consolidated_safety(class_files), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    ADVERSE_PATH.write_text(
        json.dumps(_build_consolidated_adverse(class_files), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rebuild-consolidated",
        action="store_true",
        help="Rebuild consolidated therapeutic/safety/adverse JSON after paraphrase",
    )
    args = parser.parse_args()

    if not CLASSES_DIR.is_dir():
        print(f"Missing classes dir: {CLASSES_DIR}", file=sys.stderr)
        return 1

    totals = {"indications": 0, "dosing_flags": 0, "safety_topics": 0, "adverse_topics": 0}
    for path in sorted(CLASSES_DIR.glob("*.json")):
        counts = paraphrase_class_file(path)
        for key in totals:
            totals[key] += counts[key]
        print(f"  {path.stem}: {counts}")

    if args.rebuild_consolidated:
        _rebuild_consolidated()
        print(f"Updated {THERAPEUTIC_PATH.name}, {SAFETY_PATH.name}, {ADVERSE_PATH.name}")

    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest["sections_paraphrased_at"] = str(date.today())
        manifest["sections_paraphrase_mode"] = "heuristic"
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        "Paraphrased sections — "
        f"indications: {totals['indications']}, dosing flags: {totals['dosing_flags']}, "
        f"safety topics: {totals['safety_topics']}, adverse topics: {totals['adverse_topics']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
