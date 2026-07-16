#!/usr/bin/env python3
"""Scrub invalid URLs and ClinicalKey/Elsevier chrome from class-overview catalogs.

Removes truncated links, Penn proxy hosts, and pubmed/.../0 placeholders.
Rewrites salvageable FDA proxy URLs to www.fda.gov.
Strips View In Article / Cross Reference chrome and Elsevier boilerplate.
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.services.reports.shippable_sources import (
    sanitize_reference_url,
    scrub_citation_text,
)

ROOT = Path(__file__).resolve().parents[1] / "data" / "reference" / "class_overviews"

# Do not rewrite identifiers / structural fields — only prose and URLs.
_SKIP_KEYS = frozenset({
    "class_id",
    "rule_id",
    "pair_id",
    "ref_id",
    "source_pdf",
    "status",
    "validation",
    "ingredient_rxcuis",
    "rxclass_keywords",
    "ingredient_keywords",
})


def scrub_obj(obj, stats: dict, *, parent_key: str | None = None) -> object:
    if isinstance(obj, dict):
        cleaned = {}
        for key, value in obj.items():
            if key in {"reference_url", "url", "source_url"} and isinstance(value, str):
                sanitized = sanitize_reference_url(value)
                if sanitized != value:
                    stats["urls_changed"] += 1
                if sanitized is None and value:
                    stats["urls_removed"] += 1
                    continue
                cleaned[key] = sanitized
            elif key in _SKIP_KEYS:
                cleaned[key] = scrub_obj(value, stats, parent_key=key)
            elif isinstance(value, str):
                scrubbed = scrub_citation_text(value)
                if scrubbed != value:
                    stats["citations_scrubbed"] += 1
                if scrubbed:
                    cleaned[key] = scrubbed
            else:
                cleaned[key] = scrub_obj(value, stats, parent_key=key)
        return cleaned
    if isinstance(obj, list):
        return [scrub_obj(item, stats, parent_key=parent_key) for item in obj]
    return obj


def main() -> None:
    stats = {"files": 0, "urls_removed": 0, "urls_changed": 0, "citations_scrubbed": 0}
    for path in sorted(ROOT.rglob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        before = json.dumps(data, sort_keys=True)
        cleaned = scrub_obj(data, stats)
        after = json.dumps(cleaned, sort_keys=True)
        if before != after:
            path.write_text(json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            stats["files"] += 1
            print(f"updated {path.relative_to(ROOT.parent.parent.parent)}")
    print(
        f"done files={stats['files']} urls_removed={stats['urls_removed']} "
        f"urls_changed={stats['urls_changed']} citations_scrubbed={stats['citations_scrubbed']}"
    )


if __name__ == "__main__":
    main()
