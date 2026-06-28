"""
Local SQLite catalog for clinical guideline documents and executable rules.

Stores free society guideline metadata (web/PDF links) plus hand-authored
deterministic rules seeded from backend/data/guideline_catalog.py.

This is OpenRx's own guideline database — not a scrape of Guideline Central.
PDFs are cited for audit; rules are curated simplifications.
"""

import json
import os
import sqlite3
from datetime import datetime, timezone

from backend.data.guideline_catalog import (
    CATALOG_VERSION,
    DOCUMENT_INDEX,
    GUIDELINE_DOCUMENTS,
    GUIDELINE_RULES,
)

DB_PATH = os.environ.get("OPENRX_GUIDELINES_DB", "openrx_guidelines.db")


def init_guideline_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS guideline_documents (
            document_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            society TEXT,
            specialty TEXT,
            access TEXT NOT NULL,
            web_url TEXT,
            pdf_url TEXT,
            summary TEXT,
            updated_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS guideline_rules (
            rule_id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL,
            guideline TEXT NOT NULL,
            rule_type TEXT NOT NULL,
            severity TEXT NOT NULL,
            rule_json TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES guideline_documents(document_id)
        )
    """)

    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_guideline_rules_document
        ON guideline_rules(document_id)
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS guideline_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


def _document_count() -> int:
    init_guideline_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM guideline_documents")
    count = cur.fetchone()[0]
    conn.close()
    return count


def _rule_count() -> int:
    init_guideline_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM guideline_rules WHERE active = 1")
    count = cur.fetchone()[0]
    conn.close()
    return count


def _stored_catalog_version() -> str | None:
    init_guideline_db()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT value FROM guideline_meta WHERE key = 'catalog_version'")
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None


def seed_guideline_db(force: bool = False) -> dict:
    """
    Load catalog documents and rules into SQLite.

    Re-seeds when catalog version changes or document/rule counts drift.
    """
    init_guideline_db()

    expected_docs = len(GUIDELINE_DOCUMENTS)
    expected_rules = len(GUIDELINE_RULES)
    version_ok = _stored_catalog_version() == str(CATALOG_VERSION)
    counts_ok = (
        _document_count() == expected_docs
        and _rule_count() == expected_rules
    )

    if not force and version_ok and counts_ok:
        return {
            "seeded": False,
            "catalog_version": CATALOG_VERSION,
            "document_count": _document_count(),
            "rule_count": _rule_count(),
            "db_path": DB_PATH,
        }

    now = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    if force:
        cur.execute("DELETE FROM guideline_rules")
        cur.execute("DELETE FROM guideline_documents")

    for doc in GUIDELINE_DOCUMENTS:
        cur.execute("""
            INSERT OR REPLACE INTO guideline_documents (
                document_id, title, society, specialty, access,
                web_url, pdf_url, summary, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            doc["document_id"],
            doc["title"],
            doc.get("society"),
            doc.get("specialty"),
            doc.get("access", "free"),
            doc.get("web_url"),
            doc.get("pdf_url"),
            doc.get("summary"),
            now,
        ))

    for rule in GUIDELINE_RULES:
        cur.execute("""
            INSERT OR REPLACE INTO guideline_rules (
                rule_id, document_id, guideline, rule_type, severity,
                rule_json, active, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """, (
            rule["rule_id"],
            rule["document_id"],
            rule["guideline"],
            rule["rule_type"],
            rule["severity"],
            json.dumps(rule),
            now,
        ))

    cur.execute("""
        INSERT OR REPLACE INTO guideline_meta (key, value)
        VALUES ('catalog_version', ?)
    """, (str(CATALOG_VERSION),))

    conn.commit()
    conn.close()

    return {
        "seeded": True,
        "catalog_version": CATALOG_VERSION,
        "document_count": len(GUIDELINE_DOCUMENTS),
        "rule_count": len(GUIDELINE_RULES),
        "db_path": DB_PATH,
    }


def load_guideline_documents() -> list[dict]:
    init_guideline_db()
    if _document_count() == 0:
        seed_guideline_db()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT document_id, title, society, specialty, access, web_url, pdf_url, summary
        FROM guideline_documents
        ORDER BY society, title
    """)
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return rows


def load_guideline_rules() -> list[dict]:
    init_guideline_db()
    if _document_count() == 0:
        seed_guideline_db()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        SELECT rule_json
        FROM guideline_rules
        WHERE active = 1
        ORDER BY rule_id
    """)
    rules = [json.loads(row[0]) for row in cur.fetchall()]
    conn.close()

    enriched = []
    for rule in rules:
        doc = DOCUMENT_INDEX.get(rule.get("document_id"), {})
        enriched.append({
            **rule,
            "reference_url": doc.get("web_url"),
            "pdf_url": doc.get("pdf_url"),
            "document_title": doc.get("title"),
        })

    return enriched


def guideline_db_stats() -> dict:
    init_guideline_db()
    if _document_count() == 0:
        seed_guideline_db()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM guideline_documents")
    document_count = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM guideline_rules WHERE active = 1")
    rule_count = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM guideline_documents WHERE pdf_url IS NOT NULL AND pdf_url != ''")
    pdf_count = cur.fetchone()[0]
    conn.close()

    return {
        "db_path": DB_PATH,
        "catalog_version": CATALOG_VERSION,
        "document_count": document_count,
        "rule_count": rule_count,
        "documents_with_pdf": pdf_count,
        "access_model": "free_public_guidelines_with_hand_authored_rules",
    }


if __name__ == "__main__":
    result = seed_guideline_db(force=True)
    stats = guideline_db_stats()
    print(result)
    print(stats)
