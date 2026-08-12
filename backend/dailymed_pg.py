"""PostgreSQL DailyMed bulk store access.

Reads the DailyMed tables populated by scripts/ingest_dailymed_bulk.py
(dailymed_labels / dailymed_products / dailymed_ingredients) so runtime
autocomplete can use the governed bulk store instead of the live API.

Also maintains a small write-back table (dailymed_api_discoveries) that
records medication names first seen via the live DailyMed API fallback, so
the store keeps growing as users search for products not yet in the bulk
ingest. Discovery rows feed back into the autocomplete name pool.

Connection comes from the DATABASE_URL environment variable, e.g.::

    DATABASE_URL=postgresql://openrx:password@host:5432/openrx

When DATABASE_URL is unset, or psycopg2 is not installed, every function
degrades gracefully (returns empty / no-ops) and callers fall through to
their existing SQLite / live-API paths.
"""

from __future__ import annotations

import json
import logging
import os
import threading

logger = logging.getLogger(__name__)

_pg_lock = threading.Lock()
_available: bool | None = None

_DISCOVERIES_DDL = """
CREATE TABLE IF NOT EXISTS dailymed_api_discoveries (
    id         bigserial PRIMARY KEY,
    name       text NOT NULL,
    name_norm  text NOT NULL UNIQUE,
    payload    jsonb,
    hit_count  int NOT NULL DEFAULT 1,
    first_seen timestamptz NOT NULL DEFAULT now(),
    last_seen  timestamptz NOT NULL DEFAULT now()
);
"""

_RAW_NAMES_SQL = """
SELECT DISTINCT p.product_name_norm AS raw_name
FROM dailymed_products p
JOIN dailymed_labels l ON l.id = p.label_id
WHERE length(p.product_name_norm) BETWEEN 3 AND 40
  AND p.product_name_norm NOT LIKE '%%,%%'
  AND p.product_name_norm NOT LIKE '%%/%%'
  AND lower(coalesce(l.title, '')) NOT LIKE '%%allergenic extract%%'
UNION
SELECT DISTINCT i.name_norm AS raw_name
FROM dailymed_ingredients i
JOIN dailymed_labels l ON l.id = i.label_id
WHERE i.is_active
  AND length(i.name_norm) BETWEEN 3 AND 40
  AND i.name_norm NOT LIKE '%%,%%'
  AND i.name_norm NOT LIKE '%%/%%'
  AND lower(coalesce(l.title, '')) NOT LIKE '%%allergenic extract%%'
UNION
SELECT DISTINCT d.name_norm AS raw_name
FROM dailymed_api_discoveries d
WHERE length(d.name_norm) BETWEEN 3 AND 40
"""


def _database_url() -> str:
    return (os.environ.get("DATABASE_URL") or "").strip()


def _connect():
    """New short-lived connection, or None when Postgres is unavailable."""
    url = _database_url()
    if not url:
        return None
    try:
        import psycopg2
    except ImportError:
        return None
    try:
        return psycopg2.connect(url, connect_timeout=5)
    except Exception as exc:  # noqa: BLE001 — any connect failure means "not available"
        logger.warning("DailyMed Postgres unavailable: %s", exc)
        return None


def dailymed_pg_available() -> bool:
    """True when DATABASE_URL points at a reachable Postgres (checked once)."""
    global _available
    with _pg_lock:
        if _available is not None:
            return _available
        conn = _connect()
        if conn is None:
            _available = False
            return False
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM dailymed_labels LIMIT 1")
                cur.fetchone()
                cur.execute(_DISCOVERIES_DDL)
            conn.commit()
            _available = True
        except Exception as exc:  # noqa: BLE001
            logger.warning("DailyMed Postgres schema check failed: %s", exc)
            _available = False
        finally:
            conn.close()
        return _available


def load_raw_names_pg() -> list[str]:
    """Distinct raw medication names for the autocomplete index.

    Same semantic filters as the SQLite loader in spl_bulk_db: short names,
    no combo/pack strings, allergenic extracts excluded. Returns [] when
    Postgres is unavailable so callers can fall through.
    """
    if not dailymed_pg_available():
        return []
    conn = _connect()
    if conn is None:
        return []
    try:
        with conn.cursor() as cur:
            cur.execute(_RAW_NAMES_SQL)
            return [row[0] for row in cur.fetchall() if row[0]]
    except Exception as exc:  # noqa: BLE001
        logger.warning("DailyMed Postgres name load failed: %s", exc)
        return []
    finally:
        conn.close()


def record_api_discoveries(suggestions: list[dict]) -> None:
    """Persist medications first seen via the live DailyMed API fallback.

    Best-effort fire-and-forget: never raises, never blocks the response
    path on failure. Existing rows get hit_count bumped instead.
    """
    if not suggestions or not dailymed_pg_available():
        return
    from backend.services.med_name_normalize import canonical_medication_key

    rows = []
    for s in suggestions:
        name = (s.get("name") or s.get("display_name") or "").strip()
        if not name:
            continue
        key = canonical_medication_key(name) or name.lower()
        payload = {
            k: s[k]
            for k in ("name", "display_name", "source_name", "normalized", "source")
            if k in s
        }
        rows.append((name, key, json.dumps(payload)))
    if not rows:
        return

    conn = _connect()
    if conn is None:
        return
    try:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO dailymed_api_discoveries (name, name_norm, payload)
                VALUES (%s, %s, %s::jsonb)
                ON CONFLICT (name_norm) DO UPDATE
                    SET hit_count = dailymed_api_discoveries.hit_count + 1,
                        last_seen = now()
                """,
                rows,
            )
        conn.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("DailyMed Postgres discovery write failed: %s", exc)
    finally:
        conn.close()


def dailymed_pg_stats() -> dict:
    """Row counts for health checks / debugging."""
    if not dailymed_pg_available():
        return {"available": False}
    conn = _connect()
    if conn is None:
        return {"available": False}
    try:
        stats: dict = {"available": True}
        with conn.cursor() as cur:
            for table in (
                "dailymed_labels",
                "dailymed_products",
                "dailymed_ingredients",
                "dailymed_sections",
                "dailymed_api_discoveries",
            ):
                cur.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 — fixed identifiers
                stats[table] = cur.fetchone()[0]
        return stats
    except Exception as exc:  # noqa: BLE001
        logger.warning("DailyMed Postgres stats failed: %s", exc)
        return {"available": False}
    finally:
        conn.close()
