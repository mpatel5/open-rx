from __future__ import annotations

import re
import sqlite3

from backend.services.optimization.costplus_loader import (
    DB_PATH,
    ensure_costplus_products,
    init_costplus_table,
    normalize_name,
)


def _tokens(value: str | None) -> set[str]:
    if not value:
        return set()

    cleaned = (
        value.lower()
        .replace("/", " ")
        .replace("-", " ")
        .replace("(", " ")
        .replace(")", " ")
    )

    return {
        token.strip()
        for token in cleaned.split()
        if token.strip()
    }


def _extract_prescribed_strength_mg(raw_name: str | None, generic_name: str | None) -> float | None:
    text = raw_name or generic_name or ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*mg\b", text, re.IGNORECASE)
    if not match:
        return None
    return float(match.group(1))


def _parse_row_strength_mg(strength: str | None) -> float | None:
    if not strength:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)", str(strength))
    if not match:
        return None
    return float(match.group(1))


def _score_match(
    query: str,
    row: dict,
    prescribed_strength_mg: float | None = None,
) -> int:
    """
    Assign a relevance score to a Cost Plus product.
    Higher score = better match.
    """

    display_name = (row.get("display_name") or "").lower()
    active_ingredient = (row.get("active_ingredient") or "").lower()
    form = (row.get("form") or "").lower()

    active_tokens = _tokens(active_ingredient)
    display_tokens = _tokens(display_name)

    score = 0

    # ---------------------------------------------------------
    # Exact matches
    # ---------------------------------------------------------

    if active_ingredient == query:
        score += 100

    elif display_name == query:
        score += 90

    elif query in active_tokens:
        score += 70

    elif query in display_tokens:
        score += 60

    else:
        return -999

    # ---------------------------------------------------------
    # Penalize combination products
    # ---------------------------------------------------------

    if "/" in display_name or "-" in display_name:
        score -= 40

    # ---------------------------------------------------------
    # Penalize modified-release formulations slightly
    # ---------------------------------------------------------

    if any(
        term in display_name
        for term in [
            " er",
            " xr",
            " dr",
            "extended release",
            "delayed release",
        ]
    ):
        score -= 5

    # ---------------------------------------------------------
    # NEW:
    # Prefer solid oral dosage forms over liquids.
    # This pushes expensive oral solutions lower.
    # ---------------------------------------------------------

    if any(
        term in form
        for term in [
            "solution",
            "suspension",
            "oral liquid",
            "liquid",
        ]
    ):
        score -= 20

    # ---------------------------------------------------------
    # Prefer products that are currently in stock.
    # ---------------------------------------------------------

    if row.get("in_stock"):
        score += 10

    if prescribed_strength_mg is not None:
        row_strength = _parse_row_strength_mg(row.get("strength"))
        if row_strength is not None:
            if abs(row_strength - prescribed_strength_mg) < 0.01:
                score += 45
            elif row_strength > prescribed_strength_mg:
                score -= 8
            else:
                score -= 12

    return score


def lookup_costplus_price(
    generic_name: str,
    raw_name: str | None = None,
    limit: int = 5,
) -> list[dict]:
    init_costplus_table()

    query = normalize_name(generic_name)
    prescribed_strength_mg = _extract_prescribed_strength_mg(raw_name, generic_name)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("""
        SELECT *
        FROM costplus_products
    """)

    rows = [dict(row) for row in cur.fetchall()]
    conn.close()

    scored = []

    for row in rows:
        score = _score_match(query, row, prescribed_strength_mg=prescribed_strength_mg)

        if score <= 0:
            continue

        row["match_score"] = score
        row.pop("raw_json", None)
        scored.append(row)

    scored.sort(
        key=lambda item: (
            -item["match_score"],
            -(item.get("in_stock") or 0),
            item.get("patient_price_no_shipping")
            or item.get("patient_price_with_shipping")
            or 999999,
        )
    )

    return scored[:limit]

def _summarize_match(match: dict | None) -> dict | None:
    if not match:
        return None

    return {
        "display_name": match.get("display_name"),
        "strength": match.get("strength"),
        "form": match.get("form"),
        "brand_generic": match.get("brand_generic"),
        "price_with_shipping": match.get("patient_price_with_shipping"),
        "price_without_shipping": match.get("patient_price_no_shipping"),
        "in_stock": bool(match.get("in_stock")),
        "url": match.get("url"),
        "match_score": match.get("match_score"),
    }


def _summarize_alternatives(matches: list[dict]) -> list[dict]:
    return [
        _summarize_match(match)
        for match in matches[1:5]
        if match
    ]

def build_cost_report(normalized_result: dict) -> dict:
    refresh_meta = ensure_costplus_products()
    cost_items = []

    for med in normalized_result.get("medications", []):
        # Price every entered medication so full reviews can show a cash
        # estimate or an explicit unavailable state — not only RxNorm hits.
        generic_name = med.get("generic_name") or med.get("raw_name")
        raw_name = med.get("raw_name")
        if not (str(generic_name or "").strip() or str(raw_name or "").strip()):
            continue

        matches = lookup_costplus_price(
            generic_name or raw_name,
            raw_name=raw_name,
        )

        best_match = matches[0] if matches else None

        cost_items.append({
            "raw_name": raw_name,
            "generic_name": generic_name,
            "rxcui": med.get("rxcui"),
            "source": "Cost Plus Drugs",
            "match_count": len(matches),
            "best_match": _summarize_match(best_match),
            "alternatives": _summarize_alternatives(matches),
        })

    return {
        "source": "Cost Plus Drugs Local Database",
        "catalog_refresh": refresh_meta,
        "total_medications_checked": len(cost_items),
        "medications_with_costplus_matches": sum(
            1 for item in cost_items if item["match_count"] > 0
        ),
        "cost_items": cost_items,
    }
     