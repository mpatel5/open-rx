from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from backend.utils.sqlite_util import get_sqlite_connection

from backend.paths import resolve_db_path

# Per-vendor API response caches.
CACHE_DB_PATHS: dict[str, str] = {
    "rxnorm": resolve_db_path("OPENRX_RXNORM_CACHE_DB", "openrx_rxnorm_cache.db"),
    "DailyMed": resolve_db_path("OPENRX_DAILYMED_CACHE_DB", "openrx_dailymed_cache.db"),
    "openFDA": resolve_db_path("OPENRX_OPENFDA_CACHE_DB", "openrx_openfda_cache.db"),
    "LactMed": resolve_db_path("OPENRX_LACTMED_CACHE_DB", "openrx_lactmed_cache.db"),
    "MotherToBaby": resolve_db_path(
        "OPENRX_MOTHERTOBABY_CACHE_DB",
        "openrx_mothertobaby_cache.db",
    ),
    "MedlinePlus": resolve_db_path(
        "OPENRX_MEDLINEPLUS_CACHE_DB",
        "openrx_medlineplus_cache.db",
    ),
}

# Per-source TTL defaults (seconds). Override with OPENRX_TTL_<SOURCE>_HOURS env vars.
SOURCE_TTL_HOURS = {
    "rxnorm": 60 * 24,      # 60 days — drug IDs and graph change slowly
    "DailyMed": 14 * 24,    # 14 days — SPL labels update periodically
    "openFDA": 14 * 24,     # 14 days — label sections
    "LactMed": 30 * 24,     # 30 days — LactMed monographs update periodically
    "MotherToBaby": 30 * 24,  # 30 days — MotherToBaby fact sheets update periodically
    # NLM Connect acceptable use: cache 12–24 hours.
    "MedlinePlus": 20,
    "costplus": 12,         # 12 hours — used by costplus_loader (openrx_costplus.db)
}
DEFAULT_TTL_HOURS = 7 * 24


def normalize_cache_source(source: str) -> str:
    key = source.strip()
    if key.lower() == "rxnorm":
        return "rxnorm"
    if key in CACHE_DB_PATHS:
        return key
    return key


def infer_source_from_cache_key(cache_key: str) -> str | None:
    key = cache_key.strip().lower()
    if key.startswith("rxnorm:"):
        return "rxnorm"
    if key.startswith("dailymed:"):
        return "DailyMed"
    if key.startswith("openfda:") or key.startswith("openfda_label:"):
        return "openFDA"
    if key.startswith("medlineplus:"):
        return "MedlinePlus"
    return None


def db_path_for_source(source: str) -> str:
    normalized = normalize_cache_source(source)
    path = CACHE_DB_PATHS.get(normalized)
    if path is None:
        raise ValueError(f"No cache database configured for source: {source}")
    return path


def _env_ttl_hours(source: str) -> int | None:
    normalized = normalize_cache_source(source)
    key = f"OPENRX_TTL_{normalized.upper()}_HOURS"
    raw = os.environ.get(key)
    if raw is None and normalized == "rxnorm":
        raw = os.environ.get("OPENRX_TTL_RXNORM_HOURS")
    if raw is None:
        return None
    try:
        return max(1, int(raw))
    except ValueError:
        return None


def ttl_seconds_for_source(source: str) -> int:
    normalized = normalize_cache_source(source)
    hours = _env_ttl_hours(normalized) or SOURCE_TTL_HOURS.get(normalized, DEFAULT_TTL_HOURS)
    return hours * 3600


def _parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def is_fresh(updated_at: str, ttl_seconds: int, now: datetime | None = None) -> bool:
    if ttl_seconds <= 0:
        return True

    now = now or datetime.now(timezone.utc)
    updated = _parse_timestamp(updated_at)
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)

    age_seconds = (now - updated).total_seconds()
    return age_seconds < ttl_seconds


def _init_cache_db(db_path: str) -> None:
    conn = get_sqlite_connection(db_path)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS api_cache (
            cache_key TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            data TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_api_cache_source
        ON api_cache(source)
    """)

    conn.commit()


def init_cache(source: str | None = None) -> None:
    """Initialize one vendor cache DB, or all configured caches when source is None."""
    if source is None:
        for path in CACHE_DB_PATHS.values():
            _init_cache_db(path)
        return
    _init_cache_db(db_path_for_source(source))


def get_cached_entry(
    cache_key: str,
    source: str | None = None,
) -> tuple[Any, str] | None:
    """Return ``(payload, updated_at)`` without applying TTL."""
    effective_source = source or infer_source_from_cache_key(cache_key)
    if effective_source is None:
        return None

    init_cache(effective_source)

    db_path = db_path_for_source(effective_source)
    conn = get_sqlite_connection(db_path)
    cur = conn.cursor()

    cur.execute(
        "SELECT source, data, updated_at FROM api_cache WHERE cache_key = ?",
        (cache_key,),
    )

    row = cur.fetchone()
    if not row:
        return None

    _row_source, data_json, updated_at = row
    return json.loads(data_json), updated_at


def get_cached(
    cache_key: str,
    source: str | None = None,
    ttl_seconds: int | None = None,
) -> Any | None:
    """
    Return cached JSON data when present and still fresh.

    Returns None on cache miss or expired entry so callers refetch from the API.
    """
    entry = get_cached_entry(cache_key, source=source)
    if entry is None:
        return None

    data, updated_at = entry
    effective_source = source or infer_source_from_cache_key(cache_key)
    if effective_source is None:
        return None

    ttl_source = normalize_cache_source(effective_source)
    effective_ttl = (
        ttl_seconds if ttl_seconds is not None else ttl_seconds_for_source(ttl_source)
    )

    if not is_fresh(updated_at, effective_ttl):
        return None

    return data


def has_fresh_cache(
    cache_key: str,
    source: str,
    ttl_seconds: int | None = None,
) -> bool:
    """Return True when cache_key exists and is within TTL (no JSON parse)."""
    effective_source = normalize_cache_source(source)
    init_cache(effective_source)

    db_path = db_path_for_source(effective_source)
    conn = get_sqlite_connection(db_path)
    cur = conn.cursor()
    cur.execute(
        "SELECT updated_at FROM api_cache WHERE cache_key = ?",
        (cache_key,),
    )
    row = cur.fetchone()
    if not row:
        return False

    effective_ttl = (
        ttl_seconds if ttl_seconds is not None else ttl_seconds_for_source(effective_source)
    )
    return is_fresh(row[0], effective_ttl)


def set_cached(cache_key: str, source: str, data: Any) -> None:
    normalized = normalize_cache_source(source)
    init_cache(normalized)

    now = datetime.now(timezone.utc).isoformat()
    db_path = db_path_for_source(normalized)
    conn = get_sqlite_connection(db_path)
    cur = conn.cursor()

    cur.execute(
        """
        INSERT INTO api_cache (cache_key, source, data, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(cache_key)
        DO UPDATE SET
            source = excluded.source,
            data = excluded.data,
            updated_at = excluded.updated_at
        """,
        (
            cache_key,
            normalized,
            json.dumps(data),
            now,
            now,
        ),
    )

    conn.commit()


def delete_cached(cache_key: str, source: str | None = None) -> None:
    effective_source = source or infer_source_from_cache_key(cache_key)
    targets = [db_path_for_source(effective_source)] if effective_source else list(CACHE_DB_PATHS.values())

    for db_path in targets:
        init_cache()
        conn = get_sqlite_connection(db_path)
        cur = conn.cursor()
        cur.execute("DELETE FROM api_cache WHERE cache_key = ?", (cache_key,))
        conn.commit()


def cache_stats() -> dict:
    init_cache()
    entries_by_source: dict[str, int] = {}
    db_paths: dict[str, str] = {}

    for source, path in CACHE_DB_PATHS.items():
        conn = get_sqlite_connection(path)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM api_cache")
        entries_by_source[source] = cur.fetchone()[0]
        db_paths[source] = path

    return {
        "db_paths": db_paths,
        "entries_by_source": entries_by_source,
        "ttl_hours_by_source": dict(SOURCE_TTL_HOURS),
    }
