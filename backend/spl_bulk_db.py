"""Local DailyMed SPL bulk database helpers.

The SQLite file at data/db/openrx_spl_bulk.db is populated by the DailyMed
full-release ingest (see scripts/ingest_dailymed_bulk.py when present). This
module only reads it — used for medication autocomplete and label lookups.

When the bulk DB is missing (common on PR checkouts; the file is gitignored)
or yields no suggestions, ``autocomplete_medication_names`` falls back to the
live DailyMed search API via ``backend.services.evidence.dailymed``.

Patient-facing names go through ``backend.services.med_name_normalize`` at
read time so SPL typos (e.g. ``potasium``) never surface in autocomplete.
Ingest can later persist the same helper's fields without changing callers.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from difflib import SequenceMatcher
from pathlib import Path

from backend.services.med_name_normalize import (
    canonical_medication_key,
    normalize_medication_name,
)

# Prefer whole-word query hits (penicillin …) over near-prefix cousins (penicillamine).
_WHOLE_WORD_BONUS = 0.18

_REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("OPENRX_SPL_BULK_DB") or (_REPO_ROOT / "data" / "db" / "openrx_spl_bulk.db"))

_names_lock = threading.Lock()
# Cached suggestion rows: match_key + provenance-preserving display fields.
_cached_names: list[dict] | None = None


def spl_bulk_db_available() -> bool:
    return DB_PATH.is_file()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def _is_allergenic_extract_title(title: str | None) -> bool:
    """DailyMed allergy skin-test extracts (foods, pollens, etc.) — not medications."""
    return "allergenic extract" in (title or "").strip().lower()


def _prefer_source_name(candidates: list[str], display_key: str) -> str:
    """Prefer a correctly spelled sibling when aliases collide."""
    exact = [c for c in candidates if c.strip().lower() == display_key]
    if exact:
        # Prefer the candidate that already matches cleaned form (no spelling fix).
        return sorted(exact, key=lambda c: (len(c), c.lower()))[0]
    # Only misspellings remain — shortest stable original.
    return sorted(candidates, key=lambda c: (len(c), c.lower()))[0]


def _load_autocomplete_names() -> list[dict]:
    """Distinct short drug/vitamin names suitable for patient typeahead.

    Excludes names that only appear on allergenic-extract labels (foods, pollens,
    environmental allergens used for skin testing), while keeping vitamins,
    minerals, and real drug/OTC product names.

    Spelling variants that canonicalize to the same display key are deduped;
    the correctly spelled sibling is preferred when both exist.
    """
    global _cached_names
    with _names_lock:
        if _cached_names is not None:
            return _cached_names
        if not spl_bulk_db_available():
            # No local SQLite index — try the DailyMed Postgres bulk store
            # (DATABASE_URL) before giving up and leaning on the live API.
            from backend.dailymed_pg import load_raw_names_pg

            raw_names = load_raw_names_pg()
            _cached_names = _build_autocomplete_entries(raw_names)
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

        _cached_names = _build_autocomplete_entries(
            [row["normalized_name"] for row in rows]
        )
        return _cached_names


def _build_autocomplete_entries(raw_names: list) -> list[dict]:
    """Dedupe + normalize raw name strings into autocomplete entries.

    Shared by the SQLite bulk index and the Postgres bulk store loaders.
    """
    by_key: dict[str, list[str]] = {}
    for raw in raw_names:
        raw = (raw or "").strip()
        if not raw:
            continue
        # Prefer single-token or short ingredient/brand strings over long pack labels.
        if raw.count(" ") > 3:
            continue
        key = canonical_medication_key(raw)
        if not key:
            continue
        by_key.setdefault(key, []).append(raw)

    names: list[dict] = []
    for key in sorted(by_key.keys(), key=lambda k: (len(k), k)):
        preferred = _prefer_source_name(by_key[key], key)
        result = normalize_medication_name(preferred)
        display = result["display_name"]
        if not display:
            continue
        names.append(
            {
                "match_key": key,
                "name": display,
                "source_name": result["source_name"],
                "display_name": display,
                "normalized": result["normalized"],
                "normalization_reason": result["normalization_reason"],
            }
        )
    return names


# Enough for any single-letter prefix from the SPL short-name index (~500 max).
_AUTOCOMPLETE_MAX = 600


def _suggestion_payload(entry: dict, *, score: float) -> dict:
    return {
        "name": entry["display_name"],
        "display_name": entry["display_name"],
        "source_name": entry["source_name"],
        "normalized": entry["normalized"],
        "normalization_reason": entry["normalization_reason"],
        "score": round(score, 4) if isinstance(score, float) else score,
        "source": "dailymed_spl",
    }


def _query_token_bonus(token: str, name: str) -> float:
    """Nudge name scores when the query is a whole word vs a shared stem only.

    ``penicillin`` as a word in ``penicillin g potassium`` beats fuzzy
    ``penicillamine``. For shorter stems like ``penicill``, prefer first tokens
    that need fewer extra letters (``penicillin`` +2 over ``penicillamine`` +5).
    """
    if len(token) < 5 or not name:
        return 0.0
    if re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", name):
        return _WHOLE_WORD_BONUS
    if not name.startswith(token):
        return 0.0
    first = name.split()[0]
    if first == token:
        return _WHOLE_WORD_BONUS
    if len(first) <= len(token):
        return 0.0
    extra = len(first) - len(token)
    # Fewer leftover letters in the first token → closer true match.
    return 0.16 - 0.04 * extra


def _autocomplete_from_dailymed_api(query: str, *, limit: int) -> list[dict]:
    """Live DailyMed backup when the local SPL index is missing or empty."""
    from backend.services.evidence.dailymed import autocomplete_dailymed_api
    from backend.services.normalization.dose_form_labels import annotate_dose_form_labels

    try:
        suggestions = autocomplete_dailymed_api(query, limit=limit)
    except Exception:
        return []
    if not suggestions:
        return []
    # Write-back: persist anything the bulk store didn't know about so the
    # Postgres index keeps growing (best-effort; never blocks the response).
    try:
        from backend.dailymed_pg import record_api_discoveries

        record_api_discoveries(suggestions)
    except Exception:
        pass
    # Already paid for a DailyMed round-trip — use name heuristics only so
    # RxNorm outages/timeouts cannot empty the fallback path.
    try:
        return annotate_dose_form_labels(suggestions, allow_network=False)[:limit]
    except Exception:
        return suggestions[:limit]


def autocomplete_medication_names(query: str, *, limit: int = 8) -> list[dict]:
    """
    Ranked medication name suggestions from the local DailyMed SPL index.

    Prefer the local bulk DB when present (faster, richer index). When the DB
    is missing or yields no hits, fall back to the live DailyMed search API.

    Prefix matches rank highest and are returned in full (up to the request
    limit) so typing "m" can scroll every drug that starts with M. Close
    spellings (typos) still surface via similarity for longer tokens.

    Returned ``name`` is the clean medication name for pick/storage.
    ``display_name`` may include a long route/form label in parentheses when
    known from cached/heuristic dose-form labels (e.g. ``Penicillin G Sodium
    (IV injection)``). Typeahead never blocks on live RxNorm — that enrichment
    was hanging single-worker hosts (Render) under keystroke load.
    Misspelled SPL variants are never suggested when a correct sibling exists.
    """
    from backend.services.normalization.dose_form_labels import annotate_dose_form_labels

    token = canonical_medication_key(query) if (query or "").strip() else ""
    # Fall back to simple lower strip when query is only punctuation/whitespace noise.
    if not token:
        token = (query or "").strip().lower()
    if len(token) < 1:
        return []

    limit = max(1, min(int(limit or 8), _AUTOCOMPLETE_MAX))
    names = _load_autocomplete_names()
    if not names:
        return _autocomplete_from_dailymed_api(query, limit=limit)

    # Short queries: return every prefix match so the UI can scroll the full list.
    if len(token) <= 2:
        prefix = sorted(
            (e for e in names if e["match_key"].startswith(token)),
            key=lambda e: (len(e["match_key"]), e["match_key"]),
        )
        # Name-only labels (no live RxNorm) — short queries can return hundreds.
        local = annotate_dose_form_labels(
            [_suggestion_payload(entry, score=1.0) for entry in prefix[:limit]],
            allow_network=False,
        )
        return local or _autocomplete_from_dailymed_api(query, limit=limit)

    # Prefix / substring first. Fuzzy SequenceMatcher over the full SPL index is
    # O(n) CPU and stalls a single uvicorn worker on Render when users type
    # common stems ("met", "asa"). Prefer prefix hits; only fuzzy-fill for typos
    # or a small near-neighbor sweep on longer tokens.
    scored: list[tuple[float, dict]] = []
    for entry in names:
        name = entry["match_key"]
        if name.startswith(token):
            score = 1.0 + min(len(token), 12) * 0.01
        elif token in name:
            score = 0.82
        else:
            continue
        score += _query_token_bonus(token, name)
        scored.append((score, entry))

    pool_limit = max(limit * 2, limit + 16)
    prefix_hits = len(scored)
    # Short, common stems with enough prefix hits → skip fuzzy entirely.
    # Longer tokens keep a capped near-neighbor pass (penicillin → penicillamine).
    # Typos with thin prefix hits get a larger (still capped) fuzzy budget.
    if prefix_hits >= limit and len(token) < 5:
        fuzzy_cap = 0
        stem = ""
    elif prefix_hits >= limit:
        fuzzy_cap = 120
        stem = token[: min(5, len(token))]
    else:
        fuzzy_cap = 2500
        stem = ""

    fuzzy_used = 0
    if fuzzy_cap:
        for entry in names:
            if fuzzy_used >= fuzzy_cap:
                break
            name = entry["match_key"]
            if name.startswith(token) or token in name:
                continue
            if stem and not name.startswith(stem):
                continue
            # Skip expensive similarity when lengths are wildly different.
            if abs(len(name) - len(token)) > max(6, len(token)):
                continue
            fuzzy_used += 1
            ratio = SequenceMatcher(None, token, name).ratio()
            if ratio < 0.58:
                continue
            score = ratio + _query_token_bonus(token, name)
            scored.append((score, entry))

    scored.sort(key=lambda item: (-item[0], len(item[1]["match_key"]), item[1]["match_key"]))

    # Pull a slightly larger name pool, annotate labels, then truncate to limit.
    out: list[dict] = []
    seen: set[str] = set()
    for score, entry in scored:
        key = entry["match_key"]
        if key in seen:
            continue
        seen.add(key)
        out.append(_suggestion_payload(entry, score=score))
        if len(out) >= pool_limit:
            break
    if not out:
        return _autocomplete_from_dailymed_api(query, limit=limit)
    # Cache + name heuristics only — never open N RxNorm HTTP calls per keystroke.
    annotated = annotate_dose_form_labels(out, allow_network=False)
    return annotated[:limit]
