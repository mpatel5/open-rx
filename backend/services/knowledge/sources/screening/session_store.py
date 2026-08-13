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
    "offered",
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
            CREATE INDEX IF NOT EXISTS idx_screening_sessions_review
                ON screening_sessions(clinician_review_id);
            """
        )
        # Additive columns for upgrades of older local DBs (safe if already present).
        existing = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(screening_sessions)").fetchall()
        }
        additive_columns = {
            "instrument_snapshot_json": "TEXT",
            "patient_facts_json": "TEXT NOT NULL DEFAULT '{}'",
            "offer_context_json": "TEXT NOT NULL DEFAULT '{}'",
        }
        for column_name, column_ddl in additive_columns.items():
            if column_name not in existing:
                conn.execute(
                    f"ALTER TABLE screening_sessions ADD COLUMN {column_name} {column_ddl}"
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
    facts_raw = payload.pop("patient_facts_json", None)
    payload["patient_facts"] = json.loads(facts_raw) if facts_raw else {}
    offer_raw = payload.pop("offer_context_json", None)
    payload["offer_context"] = json.loads(offer_raw) if offer_raw else {}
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
        "patient_id": payload.get("patient_id"),
        "guest_session_id": payload.get("guest_session_id"),
        "clinician_review_id": payload.get("clinician_review_id"),
        "patient_facts": payload.get("patient_facts") or {},
        "offer_context": payload.get("offer_context") or {},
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
        patient_facts: dict[str, Any] | None = None,
        offer_context: dict[str, Any] | None = None,
        status: str = "in_progress",
        completion_source: str | None = None,
        completed_at: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        if status not in SESSION_STATUSES:
            raise ValueError("invalid_session_status")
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
                    started_at, completed_at, responses_json, branching_history_json,
                    interpretation_refs_json, consent_or_acknowledgment,
                    completion_source, owner_token_hash, instrument_snapshot_json,
                    patient_facts_json, offer_context_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    patient_id,
                    guest_session_id,
                    clinician_review_id,
                    instrument_id,
                    instrument_version,
                    snapshot_id,
                    status,
                    now,
                    completed_at,
                    "{}",
                    "[]",
                    "[]",
                    int(consent_or_acknowledgment),
                    completion_source,
                    owner_hash,
                    json.dumps(instrument_snapshot or {}, sort_keys=True),
                    json.dumps(patient_facts or {}, sort_keys=True),
                    json.dumps(offer_context or {}, sort_keys=True),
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

    def create_declined_offer(
        self,
        *,
        instrument_id: str,
        instrument_version: str,
        snapshot_id: str | None,
        instrument_snapshot: dict[str, Any] | None = None,
        patient_id: str | None = None,
        guest_session_id: str | None = None,
        clinician_review_id: str | None = None,
        offer_context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], str]:
        """Persist a card-level decline with no responses, score, or screening result."""
        return self.create_session(
            instrument_id=instrument_id,
            instrument_version=instrument_version,
            snapshot_id=snapshot_id,
            instrument_snapshot=instrument_snapshot,
            patient_id=patient_id,
            guest_session_id=guest_session_id,
            clinician_review_id=clinician_review_id,
            consent_or_acknowledgment=True,
            patient_facts={},
            offer_context={
                **(offer_context or {}),
                "declined_at_offer": True,
            },
            status="declined",
            completion_source="patient_declined_offer",
            completed_at=_utcnow(),
        )

    def find_active_decline(
        self,
        *,
        instrument_id: str,
        clinician_review_id: str | None = None,
        guest_session_id: str | None = None,
        patient_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Most recent decline bound to the current review/guest/patient context."""
        conn = _connect()
        try:
            rows = conn.execute(
                """
                SELECT * FROM screening_sessions
                WHERE instrument_id = ? AND status = 'declined'
                ORDER BY completed_at DESC, updated_at DESC
                """,
                (instrument_id,),
            ).fetchall()
        finally:
            conn.close()
        for row in rows:
            payload = _row_to_dict(row)
            if clinician_review_id and payload.get("clinician_review_id") == clinician_review_id:
                return payload
            if (
                not clinician_review_id
                and guest_session_id
                and payload.get("guest_session_id") == guest_session_id
                and not payload.get("clinician_review_id")
            ):
                return payload
            if (
                not clinician_review_id
                and not guest_session_id
                and patient_id
                and payload.get("patient_id") == patient_id
            ):
                return payload
        return None

    def record_clinician_offer(
        self,
        *,
        instrument_id: str,
        instrument_version: str,
        snapshot_id: str | None,
        instrument_snapshot: dict[str, Any] | None = None,
        patient_id: str | None = None,
        guest_session_id: str | None = None,
        clinician_review_id: str | None = None,
        offer_kind: str = "initial_offer",
        actor: dict[str, Any] | None = None,
        offer_context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], str]:
        """Persist clinician offer/re-offer without creating a scored screening result.

        Prior declined/completed sessions are preserved; this inserts a new offered row.
        """
        if offer_kind not in {"initial_offer", "reoffer"}:
            raise ValueError("invalid_offer_kind")
        now = _utcnow()
        context = {
            **(offer_context or {}),
            "offer_kind": offer_kind,
            "offered_at": now,
            "actor": dict(actor or {}),
            "medication_data_creates_taps_score": False,
        }
        return self.create_session(
            instrument_id=instrument_id,
            instrument_version=instrument_version,
            snapshot_id=snapshot_id,
            instrument_snapshot=instrument_snapshot,
            patient_id=patient_id,
            guest_session_id=guest_session_id,
            clinician_review_id=clinician_review_id,
            consent_or_acknowledgment=False,
            patient_facts={},
            offer_context=context,
            status="offered",
            completion_source=f"clinician_{offer_kind}",
            completed_at=None,
        )

    def list_offers_for_context(
        self,
        *,
        instrument_id: str,
        clinician_review_id: str | None = None,
        guest_session_id: str | None = None,
        patient_id: str | None = None,
    ) -> list[dict[str, Any]]:
        conn = _connect()
        try:
            rows = conn.execute(
                """
                SELECT * FROM screening_sessions
                WHERE instrument_id = ? AND status = 'offered'
                ORDER BY rowid DESC, created_at DESC, updated_at DESC
                """,
                (instrument_id,),
            ).fetchall()
        finally:
            conn.close()
        matches: list[dict[str, Any]] = []
        for row in rows:
            payload = _row_to_dict(row)
            if clinician_review_id and payload.get("clinician_review_id") == clinician_review_id:
                matches.append(payload)
            elif (
                not clinician_review_id
                and guest_session_id
                and payload.get("guest_session_id") == guest_session_id
                and not payload.get("clinician_review_id")
            ):
                matches.append(payload)
            elif (
                not clinician_review_id
                and not guest_session_id
                and patient_id
                and payload.get("patient_id") == patient_id
            ):
                matches.append(payload)
        return matches

    def latest_offer_for_context(
        self,
        *,
        instrument_id: str,
        clinician_review_id: str | None = None,
        guest_session_id: str | None = None,
        patient_id: str | None = None,
    ) -> dict[str, Any] | None:
        offers = self.list_offers_for_context(
            instrument_id=instrument_id,
            clinician_review_id=clinician_review_id,
            guest_session_id=guest_session_id,
            patient_id=patient_id,
        )
        return offers[0] if offers else None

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
        patient_facts: dict[str, Any] | None = None,
        offer_context: dict[str, Any] | None = None,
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
        if patient_facts is not None:
            fields["patient_facts_json"] = json.dumps(patient_facts, sort_keys=True)
        if offer_context is not None:
            fields["offer_context_json"] = json.dumps(offer_context, sort_keys=True)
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
        allowed = statuses or frozenset({"completed", "declined"})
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
