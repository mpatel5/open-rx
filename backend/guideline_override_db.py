"""
SQLite store for clinical override references (guidelines + FDA label citations).

Rules live in backend/data/guideline_override_references.json — not in Python code.
"""

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = os.environ.get("OPENRX_GUIDELINE_OVERRIDE_DB", "openrx_guideline_overrides.db")
REFERENCES_FILE = Path(__file__).resolve().parent / "data" / "guideline_override_references.json"


def init_guideline_override_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS guideline_override_rules (
            rule_id TEXT PRIMARY KEY,
            family TEXT NOT NULL,
            rule_type TEXT,
            rule_json TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_guideline_override_family
        ON guideline_override_rules(family)
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS guideline_override_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def _stored_version() -> int | None:
    init_guideline_override_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT value FROM guideline_override_meta WHERE key = 'catalog_version'")
    row = cur.fetchone()
    conn.close()
    return int(row[0]) if row else None


def load_guideline_override_rules(family: str | None = None) -> list[dict]:
    ensure_guideline_override_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    if family:
        cur.execute(
            "SELECT rule_id, family, rule_type, rule_json FROM guideline_override_rules "
            "WHERE active = 1 AND family = ? ORDER BY rule_id",
            (family,),
        )
    else:
        cur.execute(
            "SELECT rule_id, family, rule_type, rule_json FROM guideline_override_rules "
            "WHERE active = 1 ORDER BY family, rule_id"
        )
    rows = cur.fetchall()
    conn.close()
    rules = []
    for rule_id, fam, rule_type, rule_json in rows:
        payload = json.loads(rule_json)
        rules.append({"rule_id": rule_id, "family": fam, "rule_type": rule_type, **payload})
    return rules


def seed_guideline_override_db() -> dict:
    init_guideline_override_db()
    data = json.loads(REFERENCES_FILE.read_text())
    version = data.get("catalog_version", 1)
    now = datetime.now(timezone.utc).isoformat()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM guideline_override_rules")
    for rule in data.get("rules", []):
        payload = {k: v for k, v in rule.items() if k not in {"rule_id", "family", "rule_type"}}
        cur.execute(
            """
            INSERT INTO guideline_override_rules
            (rule_id, family, rule_type, rule_json, active, updated_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (
                rule["rule_id"],
                rule["family"],
                rule.get("rule_type"),
                json.dumps(payload),
                now,
            ),
        )
    cur.execute(
        "INSERT INTO guideline_override_meta (key, value) VALUES ('catalog_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(version),),
    )
    cur.execute(
        "INSERT INTO guideline_override_meta (key, value) VALUES ('rule_count', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(len(data.get("rules", []))),),
    )
    conn.commit()
    conn.close()
    return {"catalog_version": version, "rule_count": len(data.get("rules", []))}


def ensure_guideline_override_db() -> None:
    init_guideline_override_db()
    expected = json.loads(REFERENCES_FILE.read_text()).get("catalog_version", 1)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM guideline_override_rules")
    count = cur.fetchone()[0]
    conn.close()
    if _stored_version() != expected or count == 0:
        seed_guideline_override_db()
