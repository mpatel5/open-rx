"""Persistent governed screening session storage."""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[5]
_DEFAULT_DB = _REPO_ROOT / "data" / "db" / "screening_sessions.db"

SESSION_STATUSES = frozenset({
    "not_started",
    "in_progress",
    "completed",
    "declined",
    "abandoned",
    "invalidated",
})


def _db_path() -> Path:
    return Path(os.environ.get("OPENRX_SCREENING_SESSION_DB", str(_DEFAULT_DB)))


def _utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    init_screening_session_db(conn)
    return conn


def init_screening_session_db(conn: sqlite3.Connection | None = None) -> None:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS screening_sessions (
                session_id TEXT PRIMARY KEY,
                patient_id TEXT,
                guest_session_id TEXT,
                clinician_review_id TEXT,
                instrument_id TEXT NOT NULL,
                instrument_version TEXT NOT NULL,
                snapshot_id TEXT,
                status TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                current_question_ref TEXT,
                responses_json TEXT NOT NULL DEFAULT '{}',
                branching_history_json TEXT NOT NULL DEFAULT '[]',
                score_result_json TEXT,
                interpretation_refs_json TEXT NOT NULL DEFAULT '[]',
                consent_or_acknowledgment INTEGER NOT NULL DEFAULT 0,
                completion_source TEXT,
                owner_token_hash TEXT,
                instrument_snapshot_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_screening_sessions_patient
                ON screening_sessions(patient_id);
            CREATE INDEX IF NOT EXISTS idx_screening_sessions_guest
                ON screening_sessions(guest_session_id);
            """
        )
        conn.commit()
    finally:
        if owns:
            conn.close()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    payload = dict(row)
    payload["responses"] = json.loads(payload.pop("responses_json") or "{}")
    payload["branching_history"] = json.loads(payload.pop("branching_history_json") or "[]")
    score_raw = payload.pop("score_result_json", None)
    payload["score_result"] = json.loads(score_raw) if score_raw else None
    payload["interpretation_refs"] = json.loads(payload.pop("interpretation_refs_json") or "[]")
    snapshot_raw = payload.pop("instrument_snapshot_json", None)
    payload["instrument_snapshot"] = json.loads(snapshot_raw) if snapshot_raw else {}
    payload["consent_or_acknowledgment"] = bool(payload.get("consent_or_acknowledgment"))
    return payload


def _public_session(payload: dict[str, Any], *, include_responses: bool) -> dict[str, Any]:
    result = {
        "session_id": payload.get("session_id"),
        "instrument_id": payload.get("instrument_id"),
        "instrument_version": payload.get("instrument_version"),
        "snapshot_id": payload.get("snapshot_id"),
        "status": payload.get("status"),
        "started_at": payload.get("started_at"),
        "completed_at": payload.get("completed_at"),
        "current_question_ref": payload.get("current_question_ref"),
        "consent_or_acknowledgment": payload.get("consent_or_acknowledgment"),
        "completion_source": payload.get("completion_source"),
    }
    if include_responses:
        result["responses"] = payload.get("responses") or {}
        result["branching_history"] = payload.get("branching_history") or []
        result["score_result"] = payload.get("score_result")
        result["interpretation_refs"] = payload.get("interpretation_refs") or []
    return result


class ScreeningSessionStore:
    def create_session(
        self,
        *,
        instrument_id: str,
        instrument_version: str,
        snapshot_id: str | None,
        instrument_snapshot: dict[str, Any] | None = None,
        patient_id: str | None = None,
        guest_session_id: str | None = None,
        clinician_review_id: str | None = None,
        consent_or_acknowledgment: bool = False,
        owner_token: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        session_id = secrets.token_urlsafe(16)
        owner_token = owner_token or secrets.token_urlsafe(24)
        owner_hash = _hash_token(owner_token)
        now = _utcnow()
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO screening_sessions (
                    session_id, patient_id, guest_session_id, clinician_review_id,
                    instrument_id, instrument_version, snapshot_id, status,
                    started_at, responses_json, branching_history_json,
                    interpretation_refs_json, consent_or_acknowledgment,
                    owner_token_hash, instrument_snapshot_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    patient_id,
                    guest_session_id,
                    clinician_review_id,
                    instrument_id,
                    instrument_version,
                    snapshot_id,
                    "in_progress",
                    now,
                    "{}",
                    "[]",
                    "[]",
                    int(consent_or_acknowledgment),
                    owner_hash,
                    json.dumps(instrument_snapshot or {}, sort_keys=True),
                    now,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_session(session_id, owner_token=owner_token, include_responses=True), owner_token

    def get_session(
        self,
        session_id: str,
        *,
        owner_token: str | None = None,
        patient_id: str | None = None,
        include_responses: bool = False,
    ) -> dict[str, Any] | None:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT * FROM screening_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        payload = _row_to_dict(row)
        if not self._authorized(payload, owner_token=owner_token, patient_id=patient_id):
            return None
        return _public_session(payload, include_responses=include_responses)

    def get_session_internal(self, session_id: str) -> dict[str, Any] | None:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT * FROM screening_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return _row_to_dict(row)

    def update_session(
        self,
        session_id: str,
        *,
        owner_token: str | None = None,
        patient_id: str | None = None,
        responses: dict[str, Any] | None = None,
        branching_history: list[dict[str, Any]] | None = None,
        current_question_ref: str | None = None,
        status: str | None = None,
        score_result: dict[str, Any] | None = None,
        interpretation_refs: list[str] | None = None,
        completed_at: str | None = None,
        completion_source: str | None = None,
    ) -> dict[str, Any] | None:
        current = self.get_session_internal(session_id)
        if current is None:
            return None
        if not self._authorized(current, owner_token=owner_token, patient_id=patient_id):
            return None
        if status and status not in SESSION_STATUSES:
            raise ValueError("invalid_session_status")
        fields: dict[str, Any] = {"updated_at": _utcnow()}
        if responses is not None:
            fields["responses_json"] = json.dumps(responses, sort_keys=True)
        if branching_history is not None:
            fields["branching_history_json"] = json.dumps(branching_history)
        if current_question_ref is not None:
            fields["current_question_ref"] = current_question_ref
        if status is not None:
            fields["status"] = status
        if score_result is not None:
            fields["score_result_json"] = json.dumps(score_result, sort_keys=True)
        if interpretation_refs is not None:
            fields["interpretation_refs_json"] = json.dumps(interpretation_refs)
        if completed_at is not None:
            fields["completed_at"] = completed_at
        if completion_source is not None:
            fields["completion_source"] = completion_source
        assignments = ", ".join(f"{key} = ?" for key in fields)
        conn = _connect()
        try:
            conn.execute(
                f"UPDATE screening_sessions SET {assignments} WHERE session_id = ?",
                (*fields.values(), session_id),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_session(
            session_id,
            owner_token=owner_token,
            patient_id=patient_id,
            include_responses=True,
        )

    def list_for_clinician_review(
        self,
        clinician_review_id: str,
        *,
        statuses: frozenset[str] | None = None,
        include_responses: bool = False,
    ) -> list[dict[str, Any]]:
        allowed = statuses or frozenset({"completed"})
        conn = _connect()
        try:
            rows = conn.execute(
                """
                SELECT * FROM screening_sessions
                WHERE clinician_review_id = ?
                ORDER BY completed_at DESC, started_at DESC
                """,
                (clinician_review_id,),
            ).fetchall()
        finally:
            conn.close()
        sessions: list[dict[str, Any]] = []
        for row in rows:
            payload = _row_to_dict(row)
            if payload.get("status") not in allowed:
                continue
            sessions.append(payload)
        return sessions

    def _authorized(
        self,
        payload: dict[str, Any],
        *,
        owner_token: str | None,
        patient_id: str | None,
    ) -> bool:
        if owner_token and _hash_token(owner_token) == payload.get("owner_token_hash"):
            return True
        if patient_id and payload.get("patient_id") and str(payload.get("patient_id")) == str(patient_id):
            return True
        return False


def _hash_token(token: str) -> str:
    import hashlib

    return hashlib.sha256(token.encode("utf-8")).hexdigest()
