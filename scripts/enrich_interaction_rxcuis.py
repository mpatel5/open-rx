"""Enrich the curated interaction catalog with ingredient RxCUIs.

Resolves each pair side's ingredient keywords to ingredient-level RxCUIs
(TTY=IN) via RxNav and writes them back as ingredient_a_rxcuis /
ingredient_b_rxcuis. Runtime matching then uses RxCUI intersection first,
falling back to the existing keyword matching for unenriched entries.

Ingestion-time tool — requires network. Run whenever pairs are added:

    python scripts/enrich_interaction_rxcuis.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services.normalization.rxnorm import resolve_to_ingredient

CATALOG_PATH = (
    Path(__file__).resolve().parents[1]
    / "data" / "reference" / "interactions" / "curated_drug_interactions.json"
)


def _resolve_keywords(keywords: list[str]) -> list[str]:
    rxcuis: list[str] = []
    for keyword in keywords or []:
        rxcui = resolve_to_ingredient(keyword)
        if rxcui and rxcui not in rxcuis:
            rxcuis.append(rxcui)
        elif not rxcui:
            print(f"    (no ingredient RxCUI for keyword: {keyword!r})")
    return rxcuis


def main() -> int:
    if not CATALOG_PATH.exists():
        print("Curated DDI catalog retired — nothing to enrich.")
        return 0
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    pairs = catalog.get("pairs") or []
    enriched = 0

    for pair in pairs:
        pair_id = pair.get("pair_id") or "?"
        print(f"  {pair_id}")
        side_a = _resolve_keywords(pair.get("ingredient_a_keywords") or [])
        side_b = _resolve_keywords(pair.get("ingredient_b_keywords") or [])
        if side_a:
            pair["ingredient_a_rxcuis"] = side_a
        if side_b:
            pair["ingredient_b_rxcuis"] = side_b
        if side_a or side_b:
            enriched += 1

    CATALOG_PATH.write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"\nEnriched {enriched}/{len(pairs)} pairs → {CATALOG_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
