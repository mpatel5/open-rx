"""Consent-based patient review submissions into a clinician case queue."""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.services.clinical.clinician_registry import (
    RegistryError,
    complete_review as registry_complete_review,
    create_patient as registry_create_patient,
    create_review as registry_create_review,
    get_patient as registry_get_patient,
    get_review as registry_get_review,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DB = _REPO_ROOT / "data" / "patient_clinician_handoff.db"


class HandoffError(Exception):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _db_path() -> Path:
    return Path(os.environ.get("OPENRX_PATIENT_HANDOFF_DB", str(_DEFAULT_DB)))


def _iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(8)}"


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    init_patient_handoff_db(conn)
    return conn


def init_patient_handoff_db(conn: sqlite3.Connection | None = None) -> None:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS patient_clinician_submissions (
                id TEXT PRIMARY KEY,
                patient_id INTEGER NOT NULL,
                patient_review_id TEXT NOT NULL,
                clinician_id INTEGER NOT NULL,
                clinician_patient_id TEXT NOT NULL,
                clinician_review_id TEXT NOT NULL,
                patient_name TEXT NOT NULL,
                clinician_name TEXT NOT NULL,
                severity TEXT NOT NULL,
                medication_count INTEGER,
                status TEXT NOT NULL DEFAULT 'submitted',
                consented_at TEXT NOT NULL,
                submitted_at TEXT NOT NULL,
                viewed_at TEXT,
                accepted_at TEXT,
                declined_at TEXT,
                decision_note TEXT,
                completed_at TEXT,
                completion_note TEXT,
                snapshot_json TEXT NOT NULL,
                UNIQUE(patient_id, patient_review_id, clinician_id)
            );

            CREATE TABLE IF NOT EXISTS patient_clinician_messages (
                id TEXT PRIMARY KEY,
                submission_id TEXT NOT NULL,
                sender_role TEXT NOT NULL,
                sender_id INTEGER NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL,
                read_at TEXT,
                FOREIGN KEY (submission_id) REFERENCES patient_clinician_submissions(id)
            );

            CREATE INDEX IF NOT EXISTS idx_handoff_clinician_submitted
                ON patient_clinician_submissions(clinician_id, submitted_at DESC);
            CREATE INDEX IF NOT EXISTS idx_handoff_patient_review
                ON patient_clinician_submissions(patient_id, patient_review_id);
            CREATE INDEX IF NOT EXISTS idx_handoff_messages_submission
                ON patient_clinician_messages(submission_id, created_at ASC);
            """
        )
        existing_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(patient_clinician_submissions)").fetchall()
        }
        for column, definition in (
            ("accepted_at", "TEXT"),
            ("declined_at", "TEXT"),
            ("decision_note", "TEXT"),
            ("completed_at", "TEXT"),
            ("completion_note", "TEXT"),
            ("completion_pdf_path", "TEXT"),
            ("clinician_dismissed_at", "TEXT"),
        ):
            if column not in existing_columns:
                conn.execute(
                    f"ALTER TABLE patient_clinician_submissions ADD COLUMN {column} {definition}"
                )
        conn.commit()
    finally:
        if owns:
            conn.close()


def _report_from_review(review: dict[str, Any]) -> dict[str, Any]:
    report = review.get("report")
    if review.get("sessionType") != "analysis" or not isinstance(report, dict):
        raise HandoffError("Only completed medication reviews can be sent to a clinician.")
    return report


def _severity_for_report(report: dict[str, Any]) -> str:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    arbitration = summary.get("arbitration") if isinstance(summary.get("arbitration"), dict) else {}
    if int(arbitration.get("hard_stop_count") or 0) > 0:
        return "high"

    risk_display = str((summary.get("risk") or {}).get("display") or "").lower()
    if "high" in risk_display or "critical" in risk_display:
        return "high"

    candidates: list[dict[str, Any]] = []
    for key in ("clinical_findings", "actions", "safety_issues"):
        value = summary.get(key)
        if isinstance(value, list):
            candidates.extend(item for item in value if isinstance(item, dict))
    result = report.get("result") if isinstance(report.get("result"), dict) else {}
    for key in ("clinical_findings", "findings", "actions", "safety_issues"):
        value = result.get(key)
        if isinstance(value, list):
            candidates.extend(item for item in value if isinstance(item, dict))

    severities = {
        str(item.get("severity") or item.get("priority") or "").strip().lower()
        for item in candidates
    }
    if severities & {"critical", "major", "high", "severe"}:
        return "high"
    if severities & {"moderate", "medium"}:
        return "medium"
    return "low"


def _patient_display_name(patient_name: str, report: dict[str, Any]) -> str:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    report_patient = summary.get("patient") if isinstance(summary.get("patient"), dict) else {}
    report_name = str(report_patient.get("name") or "").strip()
    if report_name and "unknown" not in report_name.lower():
        return report_name[:120]
    clean = str(patient_name or "").strip()
    return (clean or "OpenRx patient")[:120]


def _medication_count(review: dict[str, Any], report: dict[str, Any]) -> int | None:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    value = summary.get("medication_count")
    if value is None:
        value = review.get("medCount")
    if value is None:
        profile = review.get("intakeProfile") or report.get("intakeProfile") or {}
        medications = profile.get("medications") if isinstance(profile, dict) else None
        value = len(medications) if isinstance(medications, list) else None
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _row_value(row: sqlite3.Row, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (IndexError, KeyError):
        return default


def _row_to_dict(row: sqlite3.Row, *, include_snapshot: bool = False) -> dict[str, Any]:
    payload = {
        "id": row["id"],
        "patientReviewId": row["patient_review_id"],
        "clinicianId": int(row["clinician_id"]),
        "clinicianPatientId": row["clinician_patient_id"],
        "clinicianReviewId": row["clinician_review_id"],
        "patientName": row["patient_name"],
        "clinicianName": row["clinician_name"],
        "severity": row["severity"],
        "medicationCount": row["medication_count"],
        "status": row["status"],
        "consentedAt": row["consented_at"],
        "submittedAt": row["submitted_at"],
        "viewedAt": row["viewed_at"],
        "acceptedAt": row["accepted_at"],
        "declinedAt": row["declined_at"],
        "decisionNote": row["decision_note"],
        "completedAt": row["completed_at"],
        "completionNote": row["completion_note"],
        "hasCompletionPdf": bool(_row_value(row, "completion_pdf_path")),
        "clinicianDismissedAt": _row_value(row, "clinician_dismissed_at"),
    }
    if include_snapshot:
        try:
            payload["review"] = json.loads(row["snapshot_json"])
        except json.JSONDecodeError:
            payload["review"] = None
    return payload


def _existing_submission(
    conn: sqlite3.Connection,
    *,
    patient_id: int,
    patient_review_id: str,
    clinician_id: int,
) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT * FROM patient_clinician_submissions
        WHERE patient_id = ? AND patient_review_id = ? AND clinician_id = ?
        """,
        (patient_id, patient_review_id, clinician_id),
    ).fetchone()


def submit_review(
    *,
    patient_id: int,
    patient_name: str,
    patient_email: str | None,
    saved_review: dict[str, Any],
    clinician: dict[str, Any],
    consented: bool,
) -> dict[str, Any]:
    if not consented:
        raise HandoffError("Confirm consent before sharing this review.")
    report = _report_from_review(saved_review)
    patient_review_id = str(saved_review.get("id") or "").strip()
    if not patient_review_id:
        raise HandoffError("Saved review id is required.")
    clinician_id = int(clinician["id"])

    with _connect() as conn:
        existing = _existing_submission(
            conn,
            patient_id=patient_id,
            patient_review_id=patient_review_id,
            clinician_id=clinician_id,
        )
        if existing:
            if existing["status"] == "declined":
                raise HandoffError(
                    "This clinician declined the review. Choose another clinician.",
                    status_code=409,
                )
            return _row_to_dict(existing)
        linked = conn.execute(
            """
            SELECT clinician_patient_id
            FROM patient_clinician_submissions
            WHERE patient_id = ? AND clinician_id = ?
            ORDER BY submitted_at ASC
            LIMIT 1
            """,
            (patient_id, clinician_id),
        ).fetchone()

    display_name = _patient_display_name(patient_name, report)
    clinician_label = " ".join(
        part for part in (clinician.get("name"), clinician.get("credential")) if part
    ) or "OpenRx clinician"
    profile = saved_review.get("intakeProfile") or report.get("intakeProfile") or {}
    if not isinstance(profile, dict):
        profile = {}

    clinician_patient_id = linked["clinician_patient_id"] if linked else None
    if not clinician_patient_id:
        patient_record = registry_create_patient(
            clinician_id,
            display_name=display_name,
            environment="production",
            assigned_clinician=clinician_label,
            demographics={
                key: profile.get(key)
                for key in ("age", "sex")
                if profile.get(key) is not None
            },
            contact={"email": patient_email} if patient_email else None,
            actor=f"patient:{patient_id}",
        )
        clinician_patient_id = patient_record["id"]

    clinician_review_id = _new_id("submission-review")
    registry_create_review(
        clinician_id,
        clinician_patient_id,
        status="needs_review",
        intake_profile=profile,
        workspace={"source": "patient_submission", "patientReviewId": patient_review_id},
        intake_step="patient_submitted",
        report=report,
        actor=f"patient:{patient_id}",
        review_id=clinician_review_id,
    )

    submission_id = _new_id("submission")
    now = _iso()
    severity = _severity_for_report(report)
    snapshot_json = json.dumps(saved_review, separators=(",", ":"), ensure_ascii=False)
    with _connect() as conn:
        try:
            conn.execute(
                """
                INSERT INTO patient_clinician_submissions (
                    id, patient_id, patient_review_id, clinician_id,
                    clinician_patient_id, clinician_review_id,
                    patient_name, clinician_name, severity, medication_count,
                    status, consented_at, submitted_at, snapshot_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'submitted', ?, ?, ?)
                """,
                (
                    submission_id,
                    patient_id,
                    patient_review_id,
                    clinician_id,
                    clinician_patient_id,
                    clinician_review_id,
                    display_name,
                    clinician_label,
                    severity,
                    _medication_count(saved_review, report),
                    now,
                    now,
                    snapshot_json,
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            existing = _existing_submission(
                conn,
                patient_id=patient_id,
                patient_review_id=patient_review_id,
                clinician_id=clinician_id,
            )
            if existing:
                return _row_to_dict(existing)
            raise
        row = conn.execute(
            "SELECT * FROM patient_clinician_submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
    return _row_to_dict(row)


def list_patient_submissions(
    patient_id: int,
    patient_review_id: str | None = None,
) -> list[dict[str, Any]]:
    with _connect() as conn:
        if patient_review_id:
            rows = conn.execute(
                """
                SELECT * FROM patient_clinician_submissions
                WHERE patient_id = ? AND patient_review_id = ?
                ORDER BY submitted_at DESC
                """,
                (patient_id, patient_review_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM patient_clinician_submissions
                WHERE patient_id = ?
                ORDER BY submitted_at DESC
                """,
                (patient_id,),
            ).fetchall()
    return [_row_to_dict(row) for row in rows]


def list_clinician_inbox(clinician_id: int) -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM patient_clinician_submissions
            WHERE clinician_id = ?
              AND clinician_dismissed_at IS NULL
            ORDER BY
                CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                submitted_at DESC
            """,
            (clinician_id,),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


_DISMISSABLE_INBOX_STATUSES = {"declined", "completed"}


def dismiss_clinician_submission(clinician_id: int, submission_id: str) -> dict[str, Any]:
    """Hide a resolved submission from the clinician inbox. The patient record stays."""
    now = _iso()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM patient_clinician_submissions
            WHERE clinician_id = ? AND id = ?
            """,
            (clinician_id, submission_id),
        ).fetchone()
        if not row:
            raise HandoffError("Submission not found.", status_code=404)
        if row["status"] not in _DISMISSABLE_INBOX_STATUSES:
            raise HandoffError(
                "Decline or complete this request before removing it from your inbox.",
                status_code=409,
            )
        conn.execute(
            """
            UPDATE patient_clinician_submissions
            SET clinician_dismissed_at = COALESCE(clinician_dismissed_at, ?)
            WHERE id = ?
            """,
            (now, submission_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM patient_clinician_submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
    return _row_to_dict(updated)


def dismiss_submissions_for_clinician_patient(clinician_id: int, clinician_patient_id: str) -> int:
    """Hide every inbox item linked to a deleted clinician patient record."""
    now = _iso()
    with _connect() as conn:
        cursor = conn.execute(
            """
            UPDATE patient_clinician_submissions
            SET clinician_dismissed_at = COALESCE(clinician_dismissed_at, ?)
            WHERE clinician_id = ? AND clinician_patient_id = ?
            """,
            (now, clinician_id, clinician_patient_id),
        )
        conn.commit()
        return int(cursor.rowcount or 0)


def get_clinician_submission(clinician_id: int, submission_id: str) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM patient_clinician_submissions
            WHERE clinician_id = ? AND id = ?
            """,
            (clinician_id, submission_id),
        ).fetchone()
    if not row:
        raise HandoffError("Submission not found.", status_code=404)
    return _row_to_dict(row, include_snapshot=True)


def mark_submission_viewed(clinician_id: int, submission_id: str) -> dict[str, Any]:
    now = _iso()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM patient_clinician_submissions
            WHERE clinician_id = ? AND id = ?
            """,
            (clinician_id, submission_id),
        ).fetchone()
        if not row:
            raise HandoffError("Submission not found.", status_code=404)
        conn.execute(
            """
            UPDATE patient_clinician_submissions
            SET status = CASE WHEN status = 'submitted' THEN 'viewed' ELSE status END,
                viewed_at = COALESCE(viewed_at, ?)
            WHERE id = ?
            """,
            (now, submission_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM patient_clinician_submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
    return _row_to_dict(updated)


def decide_submission(
    clinician_id: int,
    submission_id: str,
    *,
    action: str,
    note: str | None = None,
) -> dict[str, Any]:
    clean_action = str(action or "").strip().lower()
    if clean_action not in {"accept", "decline"}:
        raise HandoffError("Decision must be accept or decline.")
    clean_note = str(note or "").strip()[:500] or None
    now = _iso()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM patient_clinician_submissions
            WHERE clinician_id = ? AND id = ?
            """,
            (clinician_id, submission_id),
        ).fetchone()
        if not row:
            raise HandoffError("Submission not found.", status_code=404)
        if row["status"] not in {"submitted", "viewed"}:
            raise HandoffError(
                f"This review is already {row['status']}.",
                status_code=409,
            )
        if clean_action == "accept":
            conn.execute(
                """
                UPDATE patient_clinician_submissions
                SET status = 'accepted', accepted_at = ?, decision_note = ?,
                    viewed_at = COALESCE(viewed_at, ?)
                WHERE id = ?
                """,
                (now, clean_note, now, submission_id),
            )
        else:
            conn.execute(
                """
                UPDATE patient_clinician_submissions
                SET status = 'declined', declined_at = ?, decision_note = ?,
                    viewed_at = COALESCE(viewed_at, ?)
                WHERE id = ?
                """,
                (now, clean_note, now, submission_id),
            )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM patient_clinician_submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
    return _row_to_dict(updated)


def complete_submission(
    clinician_id: int,
    submission_id: str,
    *,
    note: str,
    actor: str,
) -> dict[str, Any]:
    clean_note = str(note or "").strip()
    if not clean_note:
        raise HandoffError("Write a review note before sending it to the patient.")
    if len(clean_note) > 10000:
        raise HandoffError("Review notes must be 10,000 characters or fewer.")

    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM patient_clinician_submissions WHERE clinician_id = ? AND id = ?",
            (clinician_id, submission_id),
        ).fetchone()
        if not row:
            raise HandoffError("Submission not found.", status_code=404)
        if row["status"] == "completed":
            return _row_to_dict(row)
        if row["status"] != "accepted":
            raise HandoffError("Accept this review before completing it.", status_code=409)

        try:
            review = registry_get_review(clinician_id, row["clinician_review_id"])
        except RegistryError as exc:
            if exc.status_code != 404:
                raise HandoffError(str(exc), status_code=exc.status_code) from exc

            # A handoff owns an immutable report snapshot. Rebuild the linked
            # registry records when a local/demo registry has been reset so a
            # clinician can still finish the patient-authorized workflow.
            try:
                saved_review = json.loads(row["snapshot_json"])
            except (TypeError, json.JSONDecodeError) as snapshot_exc:
                raise HandoffError(
                    "The submitted review snapshot could not be restored.",
                    status_code=500,
                ) from snapshot_exc
            report = _report_from_review(saved_review)
            profile = saved_review.get("intakeProfile") or report.get("intakeProfile") or {}
            if not isinstance(profile, dict):
                profile = {}

            patient_id = row["clinician_patient_id"]
            try:
                registry_get_patient(clinician_id, patient_id)
            except RegistryError as patient_exc:
                if patient_exc.status_code != 404:
                    raise HandoffError(
                        str(patient_exc), status_code=patient_exc.status_code
                    ) from patient_exc
                patient = registry_create_patient(
                    clinician_id,
                    display_name=row["patient_name"],
                    environment="production",
                    assigned_clinician=row["clinician_name"],
                    demographics={
                        key: profile.get(key)
                        for key in ("age", "sex")
                        if profile.get(key) is not None
                    },
                    actor=actor,
                )
                patient_id = patient["id"]
                conn.execute(
                    "UPDATE patient_clinician_submissions SET clinician_patient_id = ? WHERE id = ?",
                    (patient_id, submission_id),
                )

            review = registry_create_review(
                clinician_id,
                patient_id,
                status="needs_review",
                intake_profile=profile,
                workspace={
                    "source": "patient_submission",
                    "patientReviewId": row["patient_review_id"],
                },
                intake_step="patient_submitted",
                report=report,
                actor=actor,
                review_id=row["clinician_review_id"],
            )

        try:
            workspace = dict(review.get("workspace") or {})
            workspace["clinicianNote"] = clean_note
            # Mission Control "Save case" may already finalize the registry review.
            # Still deliver the patient-facing note through the handoff thread.
            already_finalized = (
                review.get("status") == "completed" and bool(review.get("readOnly"))
            )
            if not already_finalized:
                registry_complete_review(
                    clinician_id,
                    row["clinician_review_id"],
                    report=review.get("report") or {},
                    intake_profile=review.get("intakeProfile"),
                    workspace=workspace,
                    actor=actor,
                    expected_version=review.get("recordVersion"),
                )
        except RegistryError as exc:
            raise HandoffError(str(exc), status_code=exc.status_code) from exc

        now = _iso()
        pdf_path = None
        try:
            from backend.services.clinical.handoff_pdf import write_completion_note_pdf

            pdf_path = write_completion_note_pdf(
                submission_id,
                note=clean_note,
                clinician_name=row["clinician_name"],
                patient_name=row["patient_name"],
                completed_at=now,
            )
        except Exception as exc:  # noqa: BLE001 — note delivery must still succeed
            # Keep chat delivery even if PDF generation fails.
            import logging

            logging.getLogger("openrx.handoff").warning(
                "completion PDF generation failed for %s: %s",
                submission_id,
                exc,
            )

        conn.execute(
            """
            UPDATE patient_clinician_submissions
            SET status = 'completed',
                completed_at = ?,
                completion_note = ?,
                completion_pdf_path = COALESCE(?, completion_pdf_path)
            WHERE id = ?
            """,
            (now, clean_note, str(pdf_path) if pdf_path else None, submission_id),
        )
        message_body = clean_note
        if pdf_path:
            message_body = (
                f"{clean_note}\n\n"
                "[A PDF copy of this clinician note is available to download from your inbox.]"
            )
        conn.execute(
            """
            INSERT INTO patient_clinician_messages (
                id, submission_id, sender_role, sender_id, body, created_at
            ) VALUES (?, ?, 'clinician', ?, ?, ?)
            """,
            (_new_id("message"), submission_id, clinician_id, message_body, now),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM patient_clinician_submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
    return _row_to_dict(updated)


def get_completion_pdf(
    submission_id: str,
    *,
    patient_id: int | None = None,
    clinician_id: int | None = None,
) -> tuple[Path, str]:
    """Return (pdf_path, download_filename) for an authorized completion note PDF."""
    with _connect() as conn:
        row = _owned_submission(
            conn,
            submission_id,
            patient_id=patient_id,
            clinician_id=clinician_id,
        )
        if row["status"] != "completed":
            raise HandoffError("A completion PDF is available after the clinician sends the note.", status_code=409)
        stored = _row_value(row, "completion_pdf_path")
        note = row["completion_note"] or ""
        if not stored or not Path(str(stored)).is_file():
            if not note:
                raise HandoffError("No clinician note PDF is available.", status_code=404)
            from backend.services.clinical.handoff_pdf import write_completion_note_pdf

            regenerated = write_completion_note_pdf(
                submission_id,
                note=note,
                clinician_name=row["clinician_name"],
                patient_name=row["patient_name"],
                completed_at=row["completed_at"],
            )
            conn.execute(
                """
                UPDATE patient_clinician_submissions
                SET completion_pdf_path = ?
                WHERE id = ?
                """,
                (str(regenerated), submission_id),
            )
            conn.commit()
            stored = str(regenerated)
    filename = f"openrx-clinician-note-{submission_id}.pdf"
    return Path(str(stored)), filename


def _message_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "submissionId": row["submission_id"],
        "senderRole": row["sender_role"],
        "body": row["body"],
        "createdAt": row["created_at"],
        "readAt": row["read_at"],
    }


def _owned_submission(
    conn: sqlite3.Connection,
    submission_id: str,
    *,
    patient_id: int | None = None,
    clinician_id: int | None = None,
) -> sqlite3.Row:
    if patient_id is not None:
        row = conn.execute(
            "SELECT * FROM patient_clinician_submissions WHERE id = ? AND patient_id = ?",
            (submission_id, patient_id),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM patient_clinician_submissions WHERE id = ? AND clinician_id = ?",
            (submission_id, clinician_id),
        ).fetchone()
    if not row:
        raise HandoffError("Submission not found.", status_code=404)
    return row


def list_submission_messages(
    submission_id: str,
    *,
    patient_id: int | None = None,
    clinician_id: int | None = None,
) -> list[dict[str, Any]]:
    with _connect() as conn:
        _owned_submission(
            conn,
            submission_id,
            patient_id=patient_id,
            clinician_id=clinician_id,
        )
        rows = conn.execute(
            """
            SELECT * FROM patient_clinician_messages
            WHERE submission_id = ?
            ORDER BY created_at ASC, rowid ASC
            """,
            (submission_id,),
        ).fetchall()
    return [_message_to_dict(row) for row in rows]


def create_submission_message(
    submission_id: str,
    *,
    sender_role: str,
    sender_id: int,
    body: str,
) -> dict[str, Any]:
    clean_role = str(sender_role or "").strip().lower()
    if clean_role not in {"patient", "clinician"}:
        raise HandoffError("Invalid message sender.")
    clean_body = str(body or "").strip()
    if not clean_body:
        raise HandoffError("Enter a message before sending.")
    if len(clean_body) > 2000:
        raise HandoffError("Messages must be 2,000 characters or fewer.")
    with _connect() as conn:
        submission = _owned_submission(
            conn,
            submission_id,
            patient_id=sender_id if clean_role == "patient" else None,
            clinician_id=sender_id if clean_role == "clinician" else None,
        )
        if submission["status"] not in {"accepted", "completed"}:
            raise HandoffError(
                "Messaging becomes available after the clinician accepts the review.",
                status_code=409,
            )
        message_id = _new_id("message")
        now = _iso()
        conn.execute(
            """
            INSERT INTO patient_clinician_messages (
                id, submission_id, sender_role, sender_id, body, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (message_id, submission_id, clean_role, sender_id, clean_body, now),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM patient_clinician_messages WHERE id = ?",
            (message_id,),
        ).fetchone()
    return _message_to_dict(row)
