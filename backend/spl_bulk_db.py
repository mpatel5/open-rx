"""Local DailyMed SPL bulk database helpers.

The SQLite file at data/db/openrx_spl_bulk.db is populated by the DailyMed
full-release ingest (see scripts/ingest_dailymed_bulk.py when present). This
module only reads it — used for medication autocomplete and label lookups.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from difflib import SequenceMatcher
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("OPENRX_SPL_BULK_DB") or (_REPO_ROOT / "data" / "db" / "openrx_spl_bulk.db"))

_names_lock = threading.Lock()
_cached_names: list[str] | None = None


def spl_bulk_db_available() -> bool:
    return DB_PATH.is_file()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def _is_allergenic_extract_title(title: str | None) -> bool:
    """DailyMed allergy skin-test extracts (foods, pollens, etc.) — not medications."""
    return "allergenic extract" in (title or "").strip().lower()


def _load_autocomplete_names() -> list[str]:
    """Distinct short drug/vitamin names suitable for patient typeahead.

    Excludes names that only appear on allergenic-extract labels (foods, pollens,
    environmental allergens used for skin testing), while keeping vitamins,
    minerals, and real drug/OTC product names.
    """
    global _cached_names
    with _names_lock:
        if _cached_names is not None:
            return _cached_names
        if not spl_bulk_db_available():
            _cached_names = []
            return _cached_names

        conn = _connect()
        try:
            # Keep a name if it appears on at least one non–allergenic-extract label.
            rows = conn.execute(
                """
                SELECT DISTINCT p.normalized_name AS normalized_name
                FROM spl_product_index p
                JOIN spl_labels l ON l.setid = p.setid
                WHERE length(p.normalized_name) BETWEEN 3 AND 40
                  AND p.normalized_name NOT LIKE '%,%'
                  AND p.normalized_name NOT LIKE '%/%'
                  AND lower(coalesce(l.title, '')) NOT LIKE '%allergenic extract%'
                ORDER BY length(p.normalized_name), p.normalized_name
                """
            ).fetchall()
        finally:
            conn.close()

        names: list[str] = []
        seen: set[str] = set()
        for row in rows:
            name = (row["normalized_name"] or "").strip().lower()
            if not name or name in seen:
                continue
            # Prefer single-token or short ingredient/brand strings over long pack labels.
            if name.count(" ") > 3:
                continue
            seen.add(name)
            names.append(name)
        _cached_names = names
        return _cached_names


# Enough for any single-letter prefix from the SPL short-name index (~500 max).
_AUTOCOMPLETE_MAX = 600


def autocomplete_medication_names(query: str, *, limit: int = 8) -> list[dict]:
    """
    Ranked medication name suggestions from the local DailyMed SPL index.

    Prefix matches rank highest and are returned in full (up to the request
    limit) so typing "m" can scroll every drug that starts with M. Close
    spellings (typos) still surface via similarity for longer tokens.
    """
    token = (query or "").strip().lower()
    if len(token) < 1:
        return []

    names = _load_autocomplete_names()
    if not names:
        return []

    limit = max(1, min(int(limit or 8), _AUTOCOMPLETE_MAX))

    # Short queries: return every prefix match so the UI can scroll the full list.
    if len(token) <= 2:
        prefix = sorted(n for n in names if n.startswith(token))
        return [
            {"name": name, "score": 1.0, "source": "dailymed_spl"}
            for name in prefix[:limit]
        ]

    scored: list[tuple[float, str]] = []
    for name in names:
        if name.startswith(token):
            score = 1.0 + min(len(token), 12) * 0.01
        elif token in name:
            score = 0.82
        else:
            # Skip expensive similarity when lengths are wildly different.
            if abs(len(name) - len(token)) > max(6, len(token)):
                continue
            ratio = SequenceMatcher(None, token, name).ratio()
            if ratio < 0.58:
                continue
            score = ratio
        scored.append((score, name))

    scored.sort(key=lambda item: (-item[0], len(item[1]), item[1]))

    out: list[dict] = []
    seen: set[str] = set()
    for score, name in scored:
        if name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "score": round(score, 4), "source": "dailymed_spl"})
        if len(out) >= limit:
            break
    return out
