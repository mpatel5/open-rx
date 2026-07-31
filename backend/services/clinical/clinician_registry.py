"""Server-authoritative clinician patient registry and medication review lifecycle."""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DB = _REPO_ROOT / "data" / "clinician_registry.db"

PATIENT_STATUSES = frozenset({
    "active",
    "inactive",
    "archived",
    "transferred",
    "deceased",
    "merged",
})

REVIEW_STATUSES = frozenset({
    "draft",
    "running_analysis",
    "needs_review",
    "completed",
    "archived",
    "superseded",
    "failed",
})

TERMINAL_PATIENT_STATUSES = frozenset({"archived", "transferred", "deceased", "merged"})

WORKFLOW_BUCKETS = (
    "active_patients",
    "in_progress_reviews",
    "needs_clinician_review",
    "recently_completed",
    "archived_patients",
    "demo_patients",
)


class RegistryError(Exception):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _db_path() -> Path:
    return Path(os.environ.get("OPENRX_CLINICIAN_REGISTRY_DB", str(_DEFAULT_DB)))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None = None) -> str:
    value = dt or _utcnow()
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(8)}"


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    init_clinician_registry_db(conn)
    return conn


def init_clinician_registry_db(conn: sqlite3.Connection | None = None) -> None:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS clinician_patients (
                id TEXT PRIMARY KEY,
                clinician_id INTEGER NOT NULL,
                display_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                environment TEXT NOT NULL DEFAULT 'production',
                assigned_clinician TEXT,
                demographics_json TEXT,
                date_of_birth TEXT,
                medical_record_number TEXT,
                contact_json TEXT,
                archive_reason TEXT,
                archived_at TEXT,
                archived_by TEXT,
                merged_into_patient_id TEXT,
                restored_at TEXT,
                restored_by TEXT,
                row_version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS clinician_reviews (
                id TEXT PRIMARY KEY,
                clinician_id INTEGER NOT NULL,
                patient_id TEXT NOT NULL,
                version_number INTEGER NOT NULL,
                status TEXT NOT NULL,
                based_on_review_id TEXT,
                supersedes_review_id TEXT,
                report_json TEXT,
                intake_profile_json TEXT,
                workspace_json TEXT,
                intake_step TEXT,
                lifecycle_note TEXT,
                read_only INTEGER NOT NULL DEFAULT 0,
                archive_reason TEXT,
                archived_at TEXT,
                completed_at TEXT,
                created_by TEXT,
                row_version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (patient_id) REFERENCES clinician_patients(id)
            );

            CREATE TABLE IF NOT EXISTS clinician_audit_events (
                id TEXT PRIMARY KEY,
                clinician_id INTEGER NOT NULL,
                patient_id TEXT,
                review_id TEXT,
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                reason TEXT,
                details_json TEXT,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_registry_patients_clinician
                ON clinician_patients(clinician_id);
            CREATE INDEX IF NOT EXISTS idx_registry_reviews_patient
                ON clinician_reviews(patient_id);
            CREATE INDEX IF NOT EXISTS idx_registry_reviews_clinician
                ON clinician_reviews(clinician_id);
            CREATE INDEX IF NOT EXISTS idx_registry_audit_clinician
                ON clinician_audit_events(clinician_id, created_at DESC);
            """
        )
        conn.commit()
    finally:
        if owns:
            conn.close()


def _json_loads(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _json_dumps(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value)


def _patient_row_to_dict(row: sqlite3.Row, latest_review: dict[str, Any] | None = None) -> dict[str, Any]:
    demographics = _json_loads(row["demographics_json"]) or {}
    contact = _json_loads(row["contact_json"]) or {}
    patient = {
        "id": row["id"],
        "displayName": row["display_name"],
        "status": row["status"],
        "environment": row["environment"],
        "assignedClinician": row["assigned_clinician"],
        "demographics": demographics,
        "dateOfBirth": row["date_of_birth"],
        "medicalRecordNumber": row["medical_record_number"],
        "contact": contact,
        "archiveReason": row["archive_reason"],
        "archivedAt": row["archived_at"],
        "archivedBy": row["archived_by"],
        "mergedIntoPatientId": row["merged_into_patient_id"],
        "restoredAt": row["restored_at"],
        "restoredBy": row["restored_by"],
        "recordVersion": row["row_version"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }
    if latest_review:
        patient["latestReview"] = latest_review
        patient["workflowBucket"] = derive_workflow_bucket(patient, [latest_review])
    return patient


def _review_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "patientId": row["patient_id"],
        "version": row["version_number"],
        "versionNumber": row["version_number"],
        "status": row["status"],
        "basedOnReviewId": row["based_on_review_id"],
        "supersedesReviewId": row["supersedes_review_id"],
        "report": _json_loads(row["report_json"]),
        "intakeProfile": _json_loads(row["intake_profile_json"]),
        "workspace": _json_loads(row["workspace_json"]),
        "intakeStep": row["intake_step"],
        "lifecycleNote": row["lifecycle_note"],
        "readOnly": bool(row["read_only"]),
        "archiveReason": row["archive_reason"],
        "archivedAt": row["archived_at"],
        "completedAt": row["completed_at"],
        "createdBy": row["created_by"],
        "recordVersion": row["row_version"],
        "savedAt": row["updated_at"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _append_audit(
    conn: sqlite3.Connection,
    *,
    clinician_id: int,
    action: str,
    actor: str,
    patient_id: str | None = None,
    review_id: str | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO clinician_audit_events (
            id, clinician_id, patient_id, review_id, action, actor, reason, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _new_id("audit"),
            clinician_id,
            patient_id,
            review_id,
            action,
            actor,
            reason,
            _json_dumps(details),
            _iso(),
        ),
    )


def _latest_review_for_patient(conn: sqlite3.Connection, clinician_id: int, patient_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT * FROM clinician_reviews
        WHERE clinician_id = ? AND patient_id = ?
        ORDER BY COALESCE(completed_at, updated_at, created_at) DESC
        LIMIT 1
        """,
        (clinician_id, patient_id),
    ).fetchone()
    return _review_row_to_dict(row) if row else None


def derive_workflow_bucket(patient: dict[str, Any], reviews: list[dict[str, Any]]) -> str:
    if patient.get("environment") == "demo":
        return "demo_patients"
    if patient.get("status") in TERMINAL_PATIENT_STATUSES or patient.get("archivedAt"):
        return "archived_patients"

    active_reviews = [
        review for review in reviews
        if review.get("status") not in {"archived", "superseded"}
    ]
    latest = sorted(
        active_reviews,
        key=lambda item: str(item.get("completedAt") or item.get("updatedAt") or item.get("createdAt") or ""),
        reverse=True,
    )[0] if active_reviews else None

    if not latest:
        return "active_patients" if patient.get("status") == "active" else "archived_patients"

    status = latest.get("status")
    if status == "needs_review":
        return "needs_clinician_review"
    if status in {"draft", "running_analysis"}:
        return "in_progress_reviews"
    if status == "completed":
        return "recently_completed"
    if status == "failed":
        return "needs_clinician_review"
    return "active_patients"


def workflow_counts(patients: list[dict[str, Any]]) -> dict[str, int]:
    counts = {bucket: 0 for bucket in WORKFLOW_BUCKETS}
    for patient in patients:
        bucket = patient.get("workflowBucket") or "active_patients"
        if bucket in counts:
            counts[bucket] += 1
    return counts


def _assert_patient_version(row: sqlite3.Row, expected_version: int | None) -> None:
    if expected_version is None:
        return
    if int(row["row_version"]) != int(expected_version):
        raise RegistryError("Patient record was modified by another session.", status_code=409)


def _assert_review_version(row: sqlite3.Row, expected_version: int | None) -> None:
    if expected_version is None:
        return
    if int(row["row_version"]) != int(expected_version):
        raise RegistryError("Review record was modified by another session.", status_code=409)


def list_patients(
    clinician_id: int,
    *,
    include_demo: bool = True,
    include_archived: bool = True,
) -> dict[str, Any]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM clinician_patients
            WHERE clinician_id = ?
            ORDER BY updated_at DESC
            """,
            (clinician_id,),
        ).fetchall()
        patients: list[dict[str, Any]] = []
        for row in rows:
            if not include_demo and row["environment"] == "demo":
                continue
            if not include_archived and row["status"] in TERMINAL_PATIENT_STATUSES:
                continue
            latest = _latest_review_for_patient(conn, clinician_id, row["id"])
            patient = _patient_row_to_dict(row, latest_review=latest)
            all_reviews = list_reviews_for_patient(conn, clinician_id, row["id"], include_archived=True)
            patient["workflowBucket"] = derive_workflow_bucket(patient, all_reviews)
            patients.append(patient)
        return {
            "patients": patients,
            "workflowCounts": workflow_counts(patients),
        }


def list_reviews_for_patient(
    conn: sqlite3.Connection,
    clinician_id: int,
    patient_id: str,
    *,
    include_archived: bool = True,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT * FROM clinician_reviews
        WHERE clinician_id = ? AND patient_id = ?
        ORDER BY version_number DESC, created_at DESC
        """,
        (clinician_id, patient_id),
    ).fetchall()
    reviews = [_review_row_to_dict(row) for row in rows]
    if include_archived:
        return reviews
    return [review for review in reviews if review.get("status") != "archived"]


def get_patient(clinician_id: int, patient_id: str) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, patient_id),
        ).fetchone()
        if not row:
            raise RegistryError("Patient not found.", status_code=404)
        reviews = list_reviews_for_patient(conn, clinician_id, patient_id, include_archived=True)
        patient = _patient_row_to_dict(row, latest_review=reviews[0] if reviews else None)
        patient["workflowBucket"] = derive_workflow_bucket(patient, reviews)
        patient["reviews"] = reviews
        if patient.get("status") == "merged" and patient.get("mergedIntoPatientId"):
            target = conn.execute(
                "SELECT display_name FROM clinician_patients WHERE id = ?",
                (patient["mergedIntoPatientId"],),
            ).fetchone()
            if target:
                patient["mergedIntoDisplayName"] = target["display_name"]
        return patient


def create_patient(
    clinician_id: int,
    *,
    display_name: str,
    environment: str = "production",
    assigned_clinician: str | None = None,
    demographics: dict[str, Any] | None = None,
    date_of_birth: str | None = None,
    medical_record_number: str | None = None,
    contact: dict[str, Any] | None = None,
    actor: str,
) -> dict[str, Any]:
    patient_id = _new_id("patient")
    now = _iso()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO clinician_patients (
                id, clinician_id, display_name, status, environment, assigned_clinician,
                demographics_json, date_of_birth, medical_record_number, contact_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                patient_id,
                clinician_id,
                display_name,
                environment,
                assigned_clinician,
                _json_dumps(demographics or {}),
                date_of_birth,
                medical_record_number,
                _json_dumps(contact or {}),
                now,
                now,
            ),
        )
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action="patient_created",
            actor=actor,
            patient_id=patient_id,
            details={"displayName": display_name, "environment": environment},
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM clinician_patients WHERE id = ?",
            (patient_id,),
        ).fetchone()
        return _patient_row_to_dict(row)


def create_review(
    clinician_id: int,
    patient_id: str,
    *,
    status: str = "draft",
    intake_profile: dict[str, Any] | None = None,
    workspace: dict[str, Any] | None = None,
    intake_step: str | None = None,
    report: dict[str, Any] | None = None,
    based_on_review_id: str | None = None,
    actor: str,
    review_id: str | None = None,
) -> dict[str, Any]:
    if status not in REVIEW_STATUSES:
        raise RegistryError(f"Invalid review status: {status}")
    with _connect() as conn:
        patient = conn.execute(
            "SELECT * FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, patient_id),
        ).fetchone()
        if not patient:
            raise RegistryError("Patient not found.", status_code=404)

        version_number = conn.execute(
            "SELECT COUNT(*) AS count FROM clinician_reviews WHERE patient_id = ?",
            (patient_id,),
        ).fetchone()["count"] + 1

        if based_on_review_id:
            source = conn.execute(
                "SELECT * FROM clinician_reviews WHERE clinician_id = ? AND id = ?",
                (clinician_id, based_on_review_id),
            ).fetchone()
            if not source:
                raise RegistryError("Source review not found.", status_code=404)
            if source["status"] != "completed":
                raise RegistryError("Follow-up reviews must be based on a completed review.")

        review_id = review_id or _new_id("review")
        now = _iso()
        completed_at = now if status == "completed" else None
        read_only = 1 if status == "completed" else 0
        conn.execute(
            """
            INSERT INTO clinician_reviews (
                id, clinician_id, patient_id, version_number, status,
                based_on_review_id, report_json, intake_profile_json, workspace_json,
                intake_step, lifecycle_note, read_only, completed_at, created_by,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review_id,
                clinician_id,
                patient_id,
                version_number,
                status,
                based_on_review_id,
                _json_dumps(report),
                _json_dumps(intake_profile),
                _json_dumps(workspace),
                intake_step,
                f"Version {version_number}",
                read_only,
                completed_at,
                actor,
                now,
                now,
            ),
        )
        conn.execute(
            "UPDATE clinician_patients SET updated_at = ? WHERE id = ?",
            (now, patient_id),
        )
        action = "review_follow_up_created" if based_on_review_id else "review_created"
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action=action,
            actor=actor,
            patient_id=patient_id,
            review_id=review_id,
            details={"status": status, "version": version_number, "basedOnReviewId": based_on_review_id},
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM clinician_reviews WHERE id = ?",
            (review_id,),
        ).fetchone()
        return _review_row_to_dict(row)


def complete_review(
    clinician_id: int,
    review_id: str,
    *,
    report: dict[str, Any],
    intake_profile: dict[str, Any] | None = None,
    workspace: dict[str, Any] | None = None,
    actor: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_reviews WHERE clinician_id = ? AND id = ?",
            (clinician_id, review_id),
        ).fetchone()
        if not row:
            raise RegistryError("Review not found.", status_code=404)
        if row["status"] == "completed" and row["read_only"]:
            raise RegistryError("Completed reviews are immutable.", status_code=409)
        _assert_review_version(row, expected_version)

        now = _iso()
        conn.execute(
            """
            UPDATE clinician_reviews
            SET status = 'completed',
                report_json = ?,
                intake_profile_json = COALESCE(?, intake_profile_json),
                workspace_json = COALESCE(?, workspace_json),
                lifecycle_note = ?,
                read_only = 1,
                completed_at = ?,
                updated_at = ?,
                row_version = row_version + 1
            WHERE id = ?
            """,
            (
                _json_dumps(report),
                _json_dumps(intake_profile),
                _json_dumps(workspace),
                f"Medication review completed · Version {row['version_number']}",
                now,
                now,
                review_id,
            ),
        )
        conn.execute(
            "UPDATE clinician_patients SET updated_at = ? WHERE id = ?",
            (now, row["patient_id"]),
        )
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action="review_completed",
            actor=actor,
            patient_id=row["patient_id"],
            review_id=review_id,
            details={"version": row["version_number"]},
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM clinician_reviews WHERE id = ?",
            (review_id,),
        ).fetchone()
        return _review_row_to_dict(updated)


def update_review_draft(
    clinician_id: int,
    review_id: str,
    *,
    intake_profile: dict[str, Any] | None = None,
    workspace: dict[str, Any] | None = None,
    intake_step: str | None = None,
    actor: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_reviews WHERE clinician_id = ? AND id = ?",
            (clinician_id, review_id),
        ).fetchone()
        if not row:
            raise RegistryError("Review not found.", status_code=404)
        if row["status"] == "completed":
            raise RegistryError("Cannot modify a completed review. Create a follow-up review instead.", status_code=409)
        _assert_review_version(row, expected_version)

        now = _iso()
        conn.execute(
            """
            UPDATE clinician_reviews
            SET intake_profile_json = COALESCE(?, intake_profile_json),
                workspace_json = COALESCE(?, workspace_json),
                intake_step = COALESCE(?, intake_step),
                status = 'draft',
                read_only = 0,
                lifecycle_note = COALESCE(?, lifecycle_note),
                updated_at = ?,
                row_version = row_version + 1
            WHERE id = ?
            """,
            (
                _json_dumps(intake_profile),
                _json_dumps(workspace),
                intake_step,
                f"Step: {intake_step}" if intake_step else None,
                now,
                review_id,
            ),
        )
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action="review_draft_updated",
            actor=actor,
            patient_id=row["patient_id"],
            review_id=review_id,
            details={"intakeStep": intake_step},
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM clinician_reviews WHERE id = ?",
            (review_id,),
        ).fetchone()
        return _review_row_to_dict(updated)


def archive_patient(
    clinician_id: int,
    patient_id: str,
    *,
    reason: str,
    actor: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, patient_id),
        ).fetchone()
        if not row:
            raise RegistryError("Patient not found.", status_code=404)
        _assert_patient_version(row, expected_version)
        now = _iso()
        conn.execute(
            """
            UPDATE clinician_patients
            SET status = 'archived',
                archive_reason = ?,
                archived_at = ?,
                archived_by = ?,
                updated_at = ?,
                row_version = row_version + 1
            WHERE id = ?
            """,
            (reason, now, actor, now, patient_id),
        )
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action="patient_archived",
            actor=actor,
            patient_id=patient_id,
            reason=reason,
            details={"displayName": row["display_name"]},
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM clinician_patients WHERE id = ?",
            (patient_id,),
        ).fetchone()
        return _patient_row_to_dict(updated)


def update_patient_display_name(
    clinician_id: int,
    patient_id: str,
    *,
    display_name: str,
    actor: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    name = str(display_name or "").strip()
    if not name:
        raise RegistryError("Display name is required.", status_code=400)
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, patient_id),
        ).fetchone()
        if not row:
            raise RegistryError("Patient not found.", status_code=404)
        _assert_patient_version(row, expected_version)
        now = _iso()
        conn.execute(
            """
            UPDATE clinician_patients
            SET display_name = ?,
                updated_at = ?,
                row_version = row_version + 1
            WHERE id = ?
            """,
            (name[:120], now, patient_id),
        )
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action="patient_renamed",
            actor=actor,
            patient_id=patient_id,
            details={"displayName": name[:120], "previousName": row["display_name"]},
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM clinician_patients WHERE id = ?",
            (patient_id,),
        ).fetchone()
        return _patient_row_to_dict(updated)


def restore_patient(
    clinician_id: int,
    patient_id: str,
    *,
    actor: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, patient_id),
        ).fetchone()
        if not row:
            raise RegistryError("Patient not found.", status_code=404)
        _assert_patient_version(row, expected_version)
        now = _iso()
        conn.execute(
            """
            UPDATE clinician_patients
            SET status = 'active',
                archive_reason = NULL,
                archived_at = NULL,
                archived_by = NULL,
                restored_at = ?,
                restored_by = ?,
                updated_at = ?,
                row_version = row_version + 1
            WHERE id = ?
            """,
            (now, actor, now, patient_id),
        )
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action="patient_restored",
            actor=actor,
            patient_id=patient_id,
            details={"displayName": row["display_name"]},
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM clinician_patients WHERE id = ?",
            (patient_id,),
        ).fetchone()
        return _patient_row_to_dict(updated)


def delete_patient(
    clinician_id: int,
    patient_id: str,
    *,
    actor: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, patient_id),
        ).fetchone()
        if not row:
            raise RegistryError("Patient not found.", status_code=404)
        if row["status"] != "archived":
            raise RegistryError(
                "Only archived patients can be permanently deleted.",
                status_code=409,
            )
        _assert_patient_version(row, expected_version)
        display_name = row["display_name"]
        conn.execute(
            "DELETE FROM clinician_reviews WHERE clinician_id = ? AND patient_id = ?",
            (clinician_id, patient_id),
        )
        conn.execute(
            "DELETE FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, patient_id),
        )
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action="patient_deleted",
            actor=actor,
            patient_id=None,
            reason="Permanently deleted from archive",
            details={"displayName": display_name, "deletedPatientId": patient_id},
        )
        conn.commit()
        return {"ok": True, "patientId": patient_id}


def merge_patients(
    clinician_id: int,
    source_patient_id: str,
    target_patient_id: str,
    *,
    actor: str,
    source_version: int | None = None,
    target_version: int | None = None,
) -> dict[str, Any]:
    if source_patient_id == target_patient_id:
        raise RegistryError("Cannot merge a patient into itself.")
    with _connect() as conn:
        source = conn.execute(
            "SELECT * FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, source_patient_id),
        ).fetchone()
        target = conn.execute(
            "SELECT * FROM clinician_patients WHERE clinician_id = ? AND id = ?",
            (clinician_id, target_patient_id),
        ).fetchone()
        if not source or not target:
            raise RegistryError("Both patients must exist.", status_code=404)
        _assert_patient_version(source, source_version)
        _assert_patient_version(target, target_version)

        now = _iso()
        conn.execute(
            "UPDATE clinician_reviews SET patient_id = ? WHERE patient_id = ? AND clinician_id = ?",
            (target_patient_id, source_patient_id, clinician_id),
        )
        conn.execute(
            """
            UPDATE clinician_patients
            SET status = 'merged',
                merged_into_patient_id = ?,
                archive_reason = ?,
                archived_at = ?,
                archived_by = ?,
                updated_at = ?,
                row_version = row_version + 1
            WHERE id = ?
            """,
            (
                target_patient_id,
                f"Merged into {target['display_name']}",
                now,
                actor,
                now,
                source_patient_id,
            ),
        )
        conn.execute(
            "UPDATE clinician_patients SET updated_at = ?, row_version = row_version + 1 WHERE id = ?",
            (now, target_patient_id),
        )
        _append_audit(
            conn,
            clinician_id=clinician_id,
            action="patients_merged",
            actor=actor,
            patient_id=target_patient_id,
            details={
                "sourcePatientId": source_patient_id,
                "sourceName": source["display_name"],
                "targetName": target["display_name"],
            },
        )
        conn.commit()
        return get_patient(clinician_id, target_patient_id)


def list_audit_events(
    clinician_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
    action: str | None = None,
) -> dict[str, Any]:
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    with _connect() as conn:
        params: list[Any] = [clinician_id]
        where = "WHERE clinician_id = ?"
        if action:
            where += " AND action = ?"
            params.append(action)
        total = conn.execute(
            f"SELECT COUNT(*) AS count FROM clinician_audit_events {where}",
            params,
        ).fetchone()["count"]
        rows = conn.execute(
            f"""
            SELECT * FROM clinician_audit_events
            {where}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
        events = [
            {
                "id": row["id"],
                "patientId": row["patient_id"],
                "reviewId": row["review_id"],
                "action": row["action"],
                "actor": row["actor"],
                "reason": row["reason"],
                "details": _json_loads(row["details_json"]) or {},
                "timestamp": row["created_at"],
            }
            for row in rows
        ]
        return {"events": events, "total": total, "limit": limit, "offset": offset}


def get_registry_snapshot(
    clinician_id: int,
    *,
    include_demo: bool = True,
    include_archived: bool = True,
    audit_limit: int = 50,
) -> dict[str, Any]:
    listed = list_patients(clinician_id, include_demo=include_demo, include_archived=include_archived)
    with _connect() as conn:
        review_rows = conn.execute(
            "SELECT * FROM clinician_reviews WHERE clinician_id = ? ORDER BY created_at DESC",
            (clinician_id,),
        ).fetchall()
        reviews = [_review_row_to_dict(row) for row in review_rows]
        audit = list_audit_events(clinician_id, limit=audit_limit, offset=0)
    return {
        "patients": listed["patients"],
        "reviews": reviews,
        "workflowCounts": listed["workflowCounts"],
        "auditLog": audit["events"],
    }


def get_review(clinician_id: int, review_id: str) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_reviews WHERE clinician_id = ? AND id = ?",
            (clinician_id, review_id),
        ).fetchone()
        if not row:
            raise RegistryError("Review not found.", status_code=404)
        return _review_row_to_dict(row)
