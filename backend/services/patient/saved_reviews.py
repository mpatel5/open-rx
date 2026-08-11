"""Server-side storage for patient saved medication reviews and Q&A sessions."""

from __future__ import annotations

import json
import sqlite3

from backend.services.identity.patient_auth import (
    AuthError,
    _connect,
    _iso,
    _utcnow,
    resolve_patient_id,
)

MAX_PATIENT_REVIEWS = 25


def init_patient_saved_reviews_db(conn: sqlite3.Connection | None = None) -> None:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS patient_saved_reviews (
                patient_id INTEGER NOT NULL,
                review_id TEXT NOT NULL,
                name TEXT NOT NULL,
                session_type TEXT NOT NULL,
                saved_at TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (patient_id, review_id),
                FOREIGN KEY (patient_id) REFERENCES patient_accounts(id)
            );

            CREATE INDEX IF NOT EXISTS idx_patient_saved_reviews_saved_at
                ON patient_saved_reviews(patient_id, saved_at DESC);
            """
        )
        conn.commit()
    finally:
        if owns:
            conn.close()


def _normalize_entry(entry: dict) -> dict:
    if not isinstance(entry, dict):
        raise AuthError("Invalid review payload.")
    review_id = str(entry.get("id") or "").strip()
    name = str(entry.get("name") or "").strip()
    session_type = str(entry.get("sessionType") or "analysis").strip() or "analysis"
    if not review_id:
        raise AuthError("Review id is required.")
    if not name:
        raise AuthError("Review name is required.")
    if session_type not in {"analysis", "qa"}:
        raise AuthError("Unsupported review type.")
    saved_at = str(entry.get("savedAt") or _iso(_utcnow()))
    return {
        "id": review_id,
        "name": name[:120],
        "sessionType": session_type,
        "savedAt": saved_at,
        "medCount": entry.get("medCount"),
        "risk": entry.get("risk"),
        "helpIntent": entry.get("helpIntent"),
        "findingsVariant": entry.get("findingsVariant"),
        "messages": entry.get("messages"),
        "qaMeta": entry.get("qaMeta"),
        "report": entry.get("report"),
        "intakeProfile": entry.get("intakeProfile"),
    }


def _row_to_entry(row: sqlite3.Row) -> dict:
    try:
        payload = json.loads(row["payload_json"])
    except json.JSONDecodeError:
        payload = {}
    if isinstance(payload, dict) and payload.get("id"):
        return payload
    return {
        "id": row["review_id"],
        "name": row["name"],
        "sessionType": row["session_type"],
        "savedAt": row["saved_at"],
        **(payload if isinstance(payload, dict) else {}),
    }


def list_saved_reviews(token: str | None) -> list[dict]:
    patient_id = resolve_patient_id(token)
    with _connect() as conn:
        init_patient_saved_reviews_db(conn)
        rows = conn.execute(
            """
            SELECT *
            FROM patient_saved_reviews
            WHERE patient_id = ?
            ORDER BY saved_at DESC
            LIMIT ?
            """,
            (patient_id, MAX_PATIENT_REVIEWS),
        ).fetchall()
    return [_row_to_entry(row) for row in rows]


def get_saved_review(token: str | None, review_id: str) -> dict:
    """Return one review owned by the authenticated patient."""
    patient_id = resolve_patient_id(token)
    clean_id = str(review_id or "").strip()
    if not clean_id:
        raise AuthError("Review id is required.")
    with _connect() as conn:
        init_patient_saved_reviews_db(conn)
        row = conn.execute(
            """
            SELECT *
            FROM patient_saved_reviews
            WHERE patient_id = ? AND review_id = ?
            """,
            (patient_id, clean_id),
        ).fetchone()
    if not row:
        raise AuthError("Saved review not found.", status_code=404)
    return _row_to_entry(row)


def upsert_saved_review(token: str | None, entry: dict) -> list[dict]:
    patient_id = resolve_patient_id(token)
    normalized = _normalize_entry(entry)
    now = _iso(_utcnow())
    payload_json = json.dumps(normalized, separators=(",", ":"), ensure_ascii=False)

    with _connect() as conn:
        init_patient_saved_reviews_db(conn)
        existing = conn.execute(
            """
            SELECT created_at
            FROM patient_saved_reviews
            WHERE patient_id = ? AND review_id = ?
            """,
            (patient_id, normalized["id"]),
        ).fetchone()
        created_at = existing["created_at"] if existing else now
        conn.execute(
            """
            INSERT INTO patient_saved_reviews (
                patient_id, review_id, name, session_type, saved_at,
                payload_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(patient_id, review_id) DO UPDATE SET
                name = excluded.name,
                session_type = excluded.session_type,
                saved_at = excluded.saved_at,
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (
                patient_id,
                normalized["id"],
                normalized["name"],
                normalized["sessionType"],
                normalized["savedAt"],
                payload_json,
                created_at,
                now,
            ),
        )

        rows = conn.execute(
            """
            SELECT review_id
            FROM patient_saved_reviews
            WHERE patient_id = ?
            ORDER BY saved_at DESC
            """,
            (patient_id,),
        ).fetchall()
        stale_ids = [row["review_id"] for row in rows[MAX_PATIENT_REVIEWS:]]
        if stale_ids:
            conn.executemany(
                """
                DELETE FROM patient_saved_reviews
                WHERE patient_id = ? AND review_id = ?
                """,
                [(patient_id, review_id) for review_id in stale_ids],
            )
        conn.commit()

    return list_saved_reviews(token)


def delete_saved_review(token: str | None, review_id: str) -> list[dict]:
    patient_id = resolve_patient_id(token)
    clean_id = str(review_id or "").strip()
    if not clean_id:
        raise AuthError("Review id is required.")
    with _connect() as conn:
        init_patient_saved_reviews_db(conn)
        conn.execute(
            """
            DELETE FROM patient_saved_reviews
            WHERE patient_id = ? AND review_id = ?
            """,
            (patient_id, clean_id),
        )
        conn.commit()
    return list_saved_reviews(token)
