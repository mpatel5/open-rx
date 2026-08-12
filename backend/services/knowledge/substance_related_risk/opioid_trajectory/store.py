"""Durable SQLite persistence for Opioid Safety Trajectory assessments + ML snapshots.

Follows OpenRx screening_sessions / clinician_registry conventions:
init-on-connect DDL, ISO-UTC TEXT timestamps, JSON columns, string ids.
No Alembic — CREATE TABLE IF NOT EXISTS is the migration pattern used here.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.ml_features import (
    OPIOID_ML_FEATURE_VERSION,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.models import (
    FEATURE_VERSION,
    RULE_VERSION,
)

_REPO_ROOT = Path(__file__).resolve().parents[5]
_DEFAULT_DB = _REPO_ROOT / "data" / "db" / "opioid_trajectory.db"


def _db_path() -> Path:
    return Path(os.environ.get("OPENRX_OPIOID_TRAJECTORY_DB", str(_DEFAULT_DB)))


def _utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(8)}"


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    init_opioid_trajectory_db(conn)
    return conn


def init_opioid_trajectory_db(conn: sqlite3.Connection | None = None) -> None:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS opioid_trajectory_assessments (
                id TEXT PRIMARY KEY,
                assessment_id TEXT NOT NULL,
                patient_id TEXT NOT NULL,
                assessment_date TEXT NOT NULL,
                trajectory_state TEXT NOT NULL,
                trajectory_direction TEXT NOT NULL,
                feature_version TEXT NOT NULL,
                rule_version TEXT NOT NULL,
                ml_feature_version TEXT,
                model_version TEXT,
                model_status TEXT NOT NULL DEFAULT 'disabled',
                data_completeness TEXT,
                features_json TEXT NOT NULL DEFAULT '{}',
                factors_json TEXT NOT NULL DEFAULT '[]',
                interventions_json TEXT NOT NULL DEFAULT '[]',
                missing_data_json TEXT NOT NULL DEFAULT '[]',
                source_context_json TEXT NOT NULL DEFAULT '{}',
                assessment_json TEXT NOT NULL DEFAULT '{}',
                idempotency_key TEXT NOT NULL UNIQUE,
                research_subject_key TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ost_assessments_patient_date
                ON opioid_trajectory_assessments(patient_id, assessment_date);
            CREATE INDEX IF NOT EXISTS idx_ost_assessments_assessment_id
                ON opioid_trajectory_assessments(assessment_id);

            CREATE TABLE IF NOT EXISTS opioid_ml_feature_snapshots (
                id TEXT PRIMARY KEY,
                assessment_record_id TEXT,
                patient_id TEXT NOT NULL,
                prediction_date TEXT NOT NULL,
                observation_start TEXT NOT NULL,
                observation_end TEXT NOT NULL,
                feature_version TEXT NOT NULL,
                features_json TEXT NOT NULL,
                research_subject_key TEXT,
                idempotency_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                FOREIGN KEY(assessment_record_id) REFERENCES opioid_trajectory_assessments(id)
            );
            CREATE INDEX IF NOT EXISTS idx_ost_ml_features_patient_date
                ON opioid_ml_feature_snapshots(patient_id, prediction_date);
            CREATE INDEX IF NOT EXISTS idx_ost_ml_features_version
                ON opioid_ml_feature_snapshots(feature_version);

            CREATE TABLE IF NOT EXISTS opioid_outcome_labels (
                id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                prediction_date TEXT NOT NULL,
                outcome TEXT NOT NULL,
                horizon_days INTEGER NOT NULL,
                outcome_occurred INTEGER,
                outcome_date TEXT,
                label_source TEXT NOT NULL,
                label_version TEXT NOT NULL,
                validation_status TEXT NOT NULL DEFAULT 'research_proposal',
                research_subject_key TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(patient_id, prediction_date, outcome, horizon_days, label_version)
            );
            CREATE INDEX IF NOT EXISTS idx_ost_labels_target
                ON opioid_outcome_labels(outcome, horizon_days, label_version);

            CREATE TABLE IF NOT EXISTS opioid_pain_function_snapshots (
                id TEXT PRIMARY KEY,
                assessment_record_id TEXT,
                patient_id TEXT NOT NULL,
                as_of_date TEXT NOT NULL,
                feature_version TEXT NOT NULL,
                snapshot_json TEXT NOT NULL,
                research_subject_key TEXT,
                idempotency_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                FOREIGN KEY(assessment_record_id) REFERENCES opioid_trajectory_assessments(id)
            );
            CREATE INDEX IF NOT EXISTS idx_ost_pf_patient_date
                ON opioid_pain_function_snapshots(patient_id, as_of_date);
            """
        )
        conn.commit()
    finally:
        if owns:
            conn.close()


def research_subject_key(patient_id: str | None) -> str | None:
    """Stable research-safe key derived from patient_id (not reversible here)."""
    if not patient_id:
        return None
    digest = hashlib.sha256(f"openrx-ost|{patient_id}".encode()).hexdigest()[:24]
    return f"ostsub_{digest}"


def assessment_idempotency_key(
    *,
    patient_id: str,
    assessment_date: str,
    rule_version: str,
    feature_version: str,
) -> str:
    seed = f"{patient_id}|{assessment_date}|{rule_version}|{feature_version}"
    return "ostidem_" + hashlib.sha256(seed.encode()).hexdigest()[:24]


def ml_snapshot_idempotency_key(
    *,
    patient_id: str,
    prediction_date: str,
    feature_version: str,
    observation_start: str,
    observation_end: str,
) -> str:
    seed = f"{patient_id}|{prediction_date}|{feature_version}|{observation_start}|{observation_end}"
    return "ostml_" + hashlib.sha256(seed.encode()).hexdigest()[:24]


def pain_function_idempotency_key(
    *,
    patient_id: str,
    as_of_date: str,
    feature_version: str,
) -> str:
    seed = f"{patient_id}|{as_of_date}|{feature_version}|pain_function"
    return "ostpf_" + hashlib.sha256(seed.encode()).hexdigest()[:24]


def _loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    return json.loads(raw)


def _assessment_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    payload = dict(row)
    payload["features"] = _loads(payload.pop("features_json", None), {})
    payload["factors"] = _loads(payload.pop("factors_json", None), [])
    payload["interventions"] = _loads(payload.pop("interventions_json", None), [])
    payload["missing_data"] = _loads(payload.pop("missing_data_json", None), [])
    payload["source_context"] = _loads(payload.pop("source_context_json", None), {})
    payload["assessment"] = _loads(payload.pop("assessment_json", None), {})
    return payload


def _ml_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    payload = dict(row)
    payload["features"] = _loads(payload.pop("features_json", None), {})
    return payload


class OpioidTrajectoryStore:
    """Clinical persistence for trajectory assessments and ML feature snapshots."""

    def get_assessment_by_idempotency(self, idempotency_key: str) -> dict[str, Any] | None:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT * FROM opioid_trajectory_assessments WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            return _assessment_row_to_dict(row) if row else None
        finally:
            conn.close()

    def list_assessments_for_patient(
        self,
        patient_id: str,
        *,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        conn = _connect()
        try:
            sql = """
                SELECT * FROM opioid_trajectory_assessments
                WHERE patient_id = ?
                ORDER BY assessment_date ASC, created_at ASC
            """
            params: list[Any] = [patient_id]
            if limit is not None:
                sql += " LIMIT ?"
                params.append(int(limit))
            rows = conn.execute(sql, params).fetchall()
            return [_assessment_row_to_dict(row) for row in rows]
        finally:
            conn.close()

    def persist_assessment(
        self,
        *,
        assessment: dict[str, Any],
        ml_snapshot: dict[str, Any] | None = None,
        pain_function_snapshot: dict[str, Any] | None = None,
        source_context: dict[str, Any] | None = None,
        allow_overwrite: bool = False,
    ) -> dict[str, Any]:
        """Insert assessment (+ optional ML / pain-function snapshots). Idempotent by default.

        Historical rows are never overwritten unless allow_overwrite=True
        (not used in production clinical path).
        """
        patient_id = str(assessment.get("patient_id") or "").strip()
        if not patient_id:
            raise ValueError("patient_id_required_for_persistence")
        assessment_date = str(assessment.get("assessment_date") or "").strip()
        if not assessment_date:
            raise ValueError("assessment_date_required_for_persistence")

        rule_version = str(assessment.get("rule_version") or RULE_VERSION)
        feature_version = str(
            (assessment.get("features") or {}).get("feature_version")
            or assessment.get("feature_version")
            or FEATURE_VERSION
        )
        idem = assessment_idempotency_key(
            patient_id=patient_id,
            assessment_date=assessment_date,
            rule_version=rule_version,
            feature_version=feature_version,
        )
        existing = self.get_assessment_by_idempotency(idem)
        if existing and not allow_overwrite:
            return {
                "created": False,
                "assessment_record": existing,
                "ml_feature_snapshot": self.get_ml_snapshot_for_assessment(existing["id"]),
                "pain_function_snapshot": self.get_pain_function_snapshot_for_assessment(
                    existing["id"]
                ),
            }

        now = _utcnow()
        record_id = _new_id("ostrec")
        research_key = research_subject_key(patient_id)
        assessment_id = str(assessment.get("assessment_id") or record_id)
        conn = _connect()
        try:
            if existing and allow_overwrite:
                conn.execute(
                    "DELETE FROM opioid_ml_feature_snapshots WHERE assessment_record_id = ?",
                    (existing["id"],),
                )
                conn.execute(
                    "DELETE FROM opioid_pain_function_snapshots WHERE assessment_record_id = ?",
                    (existing["id"],),
                )
                conn.execute(
                    "DELETE FROM opioid_trajectory_assessments WHERE id = ?",
                    (existing["id"],),
                )
                record_id = existing["id"]

            conn.execute(
                """
                INSERT INTO opioid_trajectory_assessments (
                    id, assessment_id, patient_id, assessment_date,
                    trajectory_state, trajectory_direction,
                    feature_version, rule_version, ml_feature_version,
                    model_version, model_status, data_completeness,
                    features_json, factors_json, interventions_json,
                    missing_data_json, source_context_json, assessment_json,
                    idempotency_key, research_subject_key, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    assessment_id,
                    patient_id,
                    assessment_date,
                    str(assessment.get("trajectory") or "insufficient_data"),
                    str(assessment.get("direction") or "insufficient_history"),
                    feature_version,
                    rule_version,
                    (ml_snapshot or {}).get("feature_version") or OPIOID_ML_FEATURE_VERSION,
                    assessment.get("model_version"),
                    str(assessment.get("predictor_status") or "disabled"),
                    assessment.get("data_completeness"),
                    json.dumps(assessment.get("features") or {}, sort_keys=True),
                    json.dumps(assessment.get("contributing_factors") or [], sort_keys=True),
                    json.dumps(assessment.get("clinical_considerations") or [], sort_keys=True),
                    json.dumps(assessment.get("missing") or [], sort_keys=True),
                    json.dumps(source_context or {}, sort_keys=True),
                    json.dumps(assessment, sort_keys=True),
                    idem,
                    research_key,
                    now,
                    now,
                ),
            )

            ml_record = None
            if ml_snapshot:
                ml_record = self._insert_ml_snapshot(
                    conn,
                    assessment_record_id=record_id,
                    patient_id=patient_id,
                    ml_snapshot=ml_snapshot,
                    research_key=research_key,
                    now=now,
                )
            pf_record = None
            if pain_function_snapshot:
                pf_record = self._insert_pain_function_snapshot(
                    conn,
                    assessment_record_id=record_id,
                    patient_id=patient_id,
                    as_of_date=assessment_date,
                    snapshot=pain_function_snapshot,
                    research_key=research_key,
                    now=now,
                )
            conn.commit()
        finally:
            conn.close()

        stored = self.get_assessment_by_idempotency(idem)
        return {
            "created": True,
            "assessment_record": stored,
            "ml_feature_snapshot": ml_record or self.get_ml_snapshot_for_assessment(record_id),
            "pain_function_snapshot": pf_record
            or self.get_pain_function_snapshot_for_assessment(record_id),
        }

    def _insert_ml_snapshot(
        self,
        conn: sqlite3.Connection,
        *,
        assessment_record_id: str | None,
        patient_id: str,
        ml_snapshot: dict[str, Any],
        research_key: str | None,
        now: str,
    ) -> dict[str, Any]:
        prediction_date = str(ml_snapshot.get("prediction_date") or "")
        observation_start = str(ml_snapshot.get("observation_start") or "")
        observation_end = str(ml_snapshot.get("observation_end") or "")
        feature_version = str(ml_snapshot.get("feature_version") or OPIOID_ML_FEATURE_VERSION)
        ml_idem = ml_snapshot_idempotency_key(
            patient_id=patient_id,
            prediction_date=prediction_date,
            feature_version=feature_version,
            observation_start=observation_start,
            observation_end=observation_end,
        )
        existing = conn.execute(
            "SELECT * FROM opioid_ml_feature_snapshots WHERE idempotency_key = ?",
            (ml_idem,),
        ).fetchone()
        if existing:
            return _ml_row_to_dict(existing)

        snapshot_id = _new_id("ostml")
        conn.execute(
            """
            INSERT INTO opioid_ml_feature_snapshots (
                id, assessment_record_id, patient_id, prediction_date,
                observation_start, observation_end, feature_version,
                features_json, research_subject_key, idempotency_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot_id,
                assessment_record_id,
                patient_id,
                prediction_date,
                observation_start,
                observation_end,
                feature_version,
                json.dumps(ml_snapshot, sort_keys=True),
                research_key,
                ml_idem,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM opioid_ml_feature_snapshots WHERE id = ?",
            (snapshot_id,),
        ).fetchone()
        return _ml_row_to_dict(row)

    def _insert_pain_function_snapshot(
        self,
        conn: sqlite3.Connection,
        *,
        assessment_record_id: str | None,
        patient_id: str,
        as_of_date: str,
        snapshot: dict[str, Any],
        research_key: str | None,
        now: str,
    ) -> dict[str, Any]:
        feature_version = str(
            snapshot.get("feature_version") or "opioid_pain_function_features_v1"
        )
        pf_idem = pain_function_idempotency_key(
            patient_id=patient_id,
            as_of_date=as_of_date,
            feature_version=feature_version,
        )
        existing = conn.execute(
            "SELECT * FROM opioid_pain_function_snapshots WHERE idempotency_key = ?",
            (pf_idem,),
        ).fetchone()
        if existing:
            payload = dict(existing)
            payload["snapshot"] = _loads(payload.pop("snapshot_json", None), {})
            return payload

        snapshot_id = _new_id("ostpf")
        conn.execute(
            """
            INSERT INTO opioid_pain_function_snapshots (
                id, assessment_record_id, patient_id, as_of_date, feature_version,
                snapshot_json, research_subject_key, idempotency_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot_id,
                assessment_record_id,
                patient_id,
                as_of_date,
                feature_version,
                json.dumps(snapshot, sort_keys=True),
                research_key,
                pf_idem,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM opioid_pain_function_snapshots WHERE id = ?",
            (snapshot_id,),
        ).fetchone()
        payload = dict(row)
        payload["snapshot"] = _loads(payload.pop("snapshot_json", None), {})
        return payload

    def get_ml_snapshot_for_assessment(self, assessment_record_id: str) -> dict[str, Any] | None:
        conn = _connect()
        try:
            row = conn.execute(
                """
                SELECT * FROM opioid_ml_feature_snapshots
                WHERE assessment_record_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (assessment_record_id,),
            ).fetchone()
            return _ml_row_to_dict(row) if row else None
        finally:
            conn.close()

    def get_pain_function_snapshot_for_assessment(
        self, assessment_record_id: str
    ) -> dict[str, Any] | None:
        conn = _connect()
        try:
            row = conn.execute(
                """
                SELECT * FROM opioid_pain_function_snapshots
                WHERE assessment_record_id = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (assessment_record_id,),
            ).fetchone()
            if not row:
                return None
            payload = dict(row)
            payload["snapshot"] = _loads(payload.pop("snapshot_json", None), {})
            return payload
        finally:
            conn.close()

    def list_pain_function_snapshots(self, patient_id: str) -> list[dict[str, Any]]:
        conn = _connect()
        try:
            rows = conn.execute(
                """
                SELECT * FROM opioid_pain_function_snapshots
                WHERE patient_id = ?
                ORDER BY as_of_date ASC
                """,
                (patient_id,),
            ).fetchall()
            results = []
            for row in rows:
                payload = dict(row)
                payload["snapshot"] = _loads(payload.pop("snapshot_json", None), {})
                results.append(payload)
            return results
        finally:
            conn.close()

    def list_ml_snapshots(
        self,
        *,
        feature_version: str = OPIOID_ML_FEATURE_VERSION,
        patient_id: str | None = None,
    ) -> list[dict[str, Any]]:
        conn = _connect()
        try:
            if patient_id:
                rows = conn.execute(
                    """
                    SELECT * FROM opioid_ml_feature_snapshots
                    WHERE feature_version = ? AND patient_id = ?
                    ORDER BY prediction_date ASC
                    """,
                    (feature_version, patient_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM opioid_ml_feature_snapshots
                    WHERE feature_version = ?
                    ORDER BY prediction_date ASC
                    """,
                    (feature_version,),
                ).fetchall()
            return [_ml_row_to_dict(row) for row in rows]
        finally:
            conn.close()

    def persist_outcome_label(self, label: dict[str, Any]) -> dict[str, Any]:
        """Store an explicitly validated research label — no heuristic inventing."""
        from backend.services.knowledge.substance_related_risk.opioid_trajectory.outcomes import (
            create_outcome_label,
        )

        validated = create_outcome_label(
            patient_id=label.get("patient_id"),
            prediction_date=str(label["prediction_date"]),
            target={
                "outcome": label["outcome"],
                "horizon_days": int(label["horizon_days"]),
            },
            outcome_occurred=label.get("outcome_occurred"),
            outcome_date=label.get("outcome_date"),
            label_source=str(label["label_source"]),
            label_version=str(label.get("label_version") or "opioid_outcome_label_v1"),
            validation_status=str(label.get("validation_status") or "research_proposal"),
        ).to_dict()
        patient_id = str(validated["patient_id"] or "").strip()
        if not patient_id:
            raise ValueError("patient_id_required")
        now = _utcnow()
        label_id = _new_id("ostlbl")
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT OR IGNORE INTO opioid_outcome_labels (
                    id, patient_id, prediction_date, outcome, horizon_days,
                    outcome_occurred, outcome_date, label_source, label_version,
                    validation_status, research_subject_key, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    label_id,
                    patient_id,
                    validated["prediction_date"],
                    validated["outcome"],
                    int(validated["horizon_days"]),
                    None
                    if validated["outcome_occurred"] is None
                    else int(bool(validated["outcome_occurred"])),
                    validated["outcome_date"],
                    validated["label_source"],
                    validated["label_version"],
                    validated["validation_status"],
                    research_subject_key(patient_id),
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                """
                SELECT * FROM opioid_outcome_labels
                WHERE patient_id = ? AND prediction_date = ?
                  AND outcome = ? AND horizon_days = ? AND label_version = ?
                """,
                (
                    patient_id,
                    validated["prediction_date"],
                    validated["outcome"],
                    int(validated["horizon_days"]),
                    validated["label_version"],
                ),
            ).fetchone()
            payload = dict(row)
            if payload.get("outcome_occurred") is not None:
                payload["outcome_occurred"] = bool(payload["outcome_occurred"])
            return payload
        finally:
            conn.close()

    def list_outcome_labels(
        self,
        *,
        outcome: str,
        horizon_days: int,
        label_version: str | None = None,
    ) -> list[dict[str, Any]]:
        conn = _connect()
        try:
            if label_version:
                rows = conn.execute(
                    """
                    SELECT * FROM opioid_outcome_labels
                    WHERE outcome = ? AND horizon_days = ? AND label_version = ?
                    ORDER BY prediction_date ASC
                    """,
                    (outcome, int(horizon_days), label_version),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM opioid_outcome_labels
                    WHERE outcome = ? AND horizon_days = ?
                    ORDER BY prediction_date ASC
                    """,
                    (outcome, int(horizon_days)),
                ).fetchall()
            results = []
            for row in rows:
                payload = dict(row)
                if payload.get("outcome_occurred") is not None:
                    payload["outcome_occurred"] = bool(payload["outcome_occurred"])
                results.append(payload)
            return results
        finally:
            conn.close()


_default_store: OpioidTrajectoryStore | None = None


def get_opioid_trajectory_store() -> OpioidTrajectoryStore:
    global _default_store
    if _default_store is None:
        _default_store = OpioidTrajectoryStore()
    return _default_store
