"""Shared RxCUI-first matching helpers.

Constraint catalogs are being migrated from name-string matching to ingredient
RxCUI (TTY=IN) matching. Every engine uses the same two primitives so the
semantics stay identical: an RxCUI intersection is a definitive match; absence
of RxCUI data on either side means "no opinion" and the caller falls through
to its existing name/class matching. Catalog RxCUIs are populated at ingestion
time by scripts/enrich_catalog_rxcuis.py.
"""

from __future__ import annotations


def med_ingredient_rxcuis(med: dict) -> set[str]:
    """Ingredient-level RxCUIs carried by a normalized medication dict."""
    return {str(item) for item in (med or {}).get("ingredient_rxcuis") or [] if item}


def rxcui_intersects(catalog_rxcuis, med: dict) -> bool:
    """True only when BOTH sides carry RxCUIs and they intersect.

    Returns False when either side has no RxCUI data — callers must treat that
    as "fall through to name matching", never as a definitive non-match.
    """
    catalog = {str(item) for item in catalog_rxcuis or [] if item}
    if not catalog:
        return False
    return bool(catalog & med_ingredient_rxcuis(med))
