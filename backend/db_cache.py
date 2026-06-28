import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any

DB_PATH = os.environ.get("OPENRX_CACHE_DB", "openrx_cache.db")

# Per-source TTL defaults (seconds). Override with OPENRX_TTL_<SOURCE>_HOURS env vars.
SOURCE_TTL_HOURS = {
    "rxnorm": 60 * 24,      # 60 days — drug IDs and graph change slowly
    "DailyMed": 14 * 24,    # 14 days — SPL labels update periodically
    "openFDA": 14 * 24,     # 14 days — label sections
    "costplus": 12,         # 12 hours — prices and stock change often
}
DEFAULT_TTL_HOURS = 7 * 24


def _env_ttl_hours(source: str) -> int | None:
    key = f"OPENRX_TTL_{source.upper()}_HOURS"
    raw = os.environ.get(key)
    if raw is None:
        return None
    try:
        return max(1, int(raw))
    except ValueError:
        return None


def ttl_seconds_for_source(source: str) -> int:
    hours = _env_ttl_hours(source) or SOURCE_TTL_HOURS.get(source, DEFAULT_TTL_HOURS)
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


def init_cache():
    conn = sqlite3.connect(DB_PATH)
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
    conn.close()


def get_cached(
    cache_key: str,
    source: str | None = None,
    ttl_seconds: int | None = None,
) -> Any | None:
    """
    Return cached JSON data when present and still fresh.

    Returns None on cache miss or expired entry so callers refetch from the API.
    """
    init_cache()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute(
        "SELECT source, data, updated_at FROM api_cache WHERE cache_key = ?",
        (cache_key,),
    )

    row = cur.fetchone()
    conn.close()

    if not row:
        return None

    row_source, data_json, updated_at = row
    effective_source = source or row_source
    effective_ttl = ttl_seconds if ttl_seconds is not None else ttl_seconds_for_source(effective_source)

    if not is_fresh(updated_at, effective_ttl):
        return None

    return json.loads(data_json)


def set_cached(cache_key: str, source: str, data: Any):
    init_cache()

    now = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(DB_PATH)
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
            source,
            json.dumps(data),
            now,
            now,
        ),
    )

    conn.commit()
    conn.close()


def delete_cached(cache_key: str):
    init_cache()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM api_cache WHERE cache_key = ?", (cache_key,))
    conn.commit()
    conn.close()


def cache_stats() -> dict:
    init_cache()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT source, COUNT(*) FROM api_cache GROUP BY source")
    rows = cur.fetchall()
    conn.close()

    return {
        "db_path": DB_PATH,
        "entries_by_source": {source: count for source, count in rows},
        "ttl_hours_by_source": dict(SOURCE_TTL_HOURS),
    }
