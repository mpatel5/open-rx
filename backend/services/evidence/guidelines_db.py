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
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_guideline_chunks_category
            ON guideline_chunks (category)
        """)
        conn.commit()


def insert_chunks(chunks: list[dict]) -> None:
    rows = [
        (
            c["source_url"],
            c["document_title"],
            c["category"],
            c["chunk_text"],
            c["embedding"].astype(np.float32).tobytes(),
            datetime.now(timezone.utc).isoformat(),
        )
        for c in chunks
    ]
    with sqlite3.connect(DB_PATH) as conn:
        conn.executemany(
            """
            INSERT INTO guideline_chunks
                (source_url, document_title, category, chunk_text, embedding, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    print(f"Inserted {len(rows)} chunks into guideline_chunks.")


def load_all_embeddings() -> tuple:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT id, chunk_text, source_url, document_title, category, embedding FROM guideline_chunks"
        ).fetchall()

    if not rows:
        return [], [], [], np.empty((0, 384), dtype=np.float32)

    ids, texts, metadatas, vecs = [], [], [], []
    for row_id, chunk_text, source_url, document_title, category, blob in rows:
        ids.append(row_id)
        texts.append(chunk_text)
        metadatas.append({"source_url": source_url, "document_title": document_title, "category": category})
        vecs.append(np.frombuffer(blob, dtype=np.float32))

    matrix = np.stack(vecs, axis=0)
    return ids, texts, metadatas, matrix


def chunk_count() -> int:
    with sqlite3.connect(DB_PATH) as conn:
        return conn.execute("SELECT COUNT(*) FROM guideline_chunks").fetchone()[0]


if __name__ == "__main__":
    init_guidelines_db()
    print(f"Guidelines DB initialized at {DB_PATH}")
