import sqlite3
import json
import numpy as np
from datetime import datetime, timezone

from backend.paths import resolve_db_path

DB_PATH = resolve_db_path("OPENRX_GUIDELINES_DB", "openrx_guidelines.db")


def init_guidelines_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS guideline_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_url TEXT NOT NULL,
                document_title TEXT NOT NULL,
                category TEXT NOT NULL,
                chunk_text TEXT NOT NULL,
                embedding BLOB NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        try:
            conn.execute("ALTER TABLE guideline_chunks ADD COLUMN guideline_id TEXT")
        except sqlite3.OperationalError:
            pass
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_guideline_chunks_category
            ON guideline_chunks (category)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_guideline_chunks_guideline_id
            ON guideline_chunks (guideline_id)
        """)
        conn.commit()


def _ensure_db() -> None:
    init_guidelines_db()


def insert_chunks(chunks: list[dict]) -> None:
    rows = [
        (
            c["source_url"],
            c["document_title"],
            c["category"],
            c["chunk_text"],
            c["embedding"].astype(np.float32).tobytes(),
            datetime.now(timezone.utc).isoformat(),
            c.get("guideline_id"),
        )
        for c in chunks
    ]
    with sqlite3.connect(DB_PATH) as conn:
        conn.executemany(
            """
            INSERT INTO guideline_chunks
                (source_url, document_title, category, chunk_text, embedding, created_at, guideline_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    print(f"Inserted {len(rows)} chunks into guideline_chunks.")


def load_all_embeddings() -> dict:
    _ensure_db()
    with sqlite3.connect(DB_PATH) as conn:
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(guideline_chunks)").fetchall()
        }
        has_guideline_id = "guideline_id" in columns
        if has_guideline_id:
            rows = conn.execute(
                """
                SELECT id, chunk_text, source_url, document_title, category, embedding, guideline_id
                FROM guideline_chunks
                """
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, chunk_text, source_url, document_title, category, embedding, NULL
                FROM guideline_chunks
                """
            ).fetchall()

    if not rows:
        return {
            "ids": [],
            "texts": [],
            "metadatas": [],
            "matrix": np.empty((0, 384), dtype=np.float16),
            "by_guideline_id": {},
        }

    ids, texts, metadatas, vecs = [], [], [], []
    by_guideline_id: dict[str, list[int]] = {}
    for row_idx, (row_id, chunk_text, source_url, document_title, category, blob, guideline_id) in enumerate(
        rows,
    ):
        ids.append(row_id)
        texts.append(chunk_text)
        metadatas.append({
            "source_url": source_url,
            "document_title": document_title,
            "category": category,
            "guideline_id": guideline_id,
        })
        vecs.append(np.frombuffer(blob, dtype=np.float32))
        if guideline_id:
            by_guideline_id.setdefault(str(guideline_id).lower(), []).append(row_idx)

    matrix = np.stack(vecs, axis=0).astype(np.float16)
    return {
        "ids": ids,
        "texts": texts,
        "metadatas": metadatas,
        "matrix": matrix,
        "by_guideline_id": by_guideline_id,
    }


def chunk_count() -> int:
    _ensure_db()
    with sqlite3.connect(DB_PATH) as conn:
        return conn.execute("SELECT COUNT(*) FROM guideline_chunks").fetchone()[0]


def delete_chunks_for_source_urls(source_urls: list[str]) -> int:
    """Remove indexed chunks for the given canonical source URLs."""
    if not source_urls:
        return 0
    _ensure_db()
    placeholders = ",".join("?" for _ in source_urls)
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.execute(
            f"DELETE FROM guideline_chunks WHERE source_url IN ({placeholders})",
            source_urls,
        )
        conn.commit()
        return cursor.rowcount


def index_version_label() -> str | None:
    """Return a YYYY-MM label for the newest indexed chunk batch."""
    _ensure_db()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT MAX(created_at) FROM guideline_chunks").fetchone()
    if not row or not row[0]:
        return None
    return str(row[0])[:7]


if __name__ == "__main__":
    init_guidelines_db()
    print(f"Guidelines DB initialized at {DB_PATH}")
