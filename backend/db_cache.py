import json
import sqlite3
from datetime import datetime, timezone

DB_PATH = "openrx_cache.db"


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

    conn.commit()
    conn.close()


def get_cached(cache_key: str):
    init_cache()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute(
        "SELECT data FROM api_cache WHERE cache_key = ?",
        (cache_key,)
    )

    row = cur.fetchone()
    conn.close()

    if not row:
        return None

    return json.loads(row[0])


def set_cached(cache_key: str, source: str, data: dict):
    init_cache()

    now = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO api_cache (cache_key, source, data, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(cache_key)
        DO UPDATE SET
            data = excluded.data,
            updated_at = excluded.updated_at
    """, (
        cache_key,
        source,
        json.dumps(data),
        now,
        now
    ))

    conn.commit()
    conn.close()