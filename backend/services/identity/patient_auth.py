"""Patient account OAuth sign-in and session management."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.services.identity.oauth_tokens import (
    APPLE_CLIENT_ID,
    GOOGLE_CLIENT_ID,
    OAuthVerificationError,
    verify_apple_id_token,
    verify_google_id_token,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DB = _REPO_ROOT / "data" / "patient_accounts.db"


def _db_path() -> Path:
    return Path(os.environ.get("OPENRX_PATIENT_AUTH_DB", str(_DEFAULT_DB)))

SESSION_TTL = timedelta(days=30)
PASSWORD_MIN_LENGTH = 8
_PBKDF2_ITERATIONS = 600_000
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DEV_MODE = os.environ.get("OPENRX_AUTH_DEV_MODE", "1") == "1"
_SUPPORTED_PROVIDERS = {"google", "apple"}
_DEV_OAUTH_PROVIDERS = _SUPPORTED_PROVIDERS | {"patient"}
DEV_PATIENT_EMAIL = os.environ.get("OPENRX_DEV_PATIENT_EMAIL", "dev@openrx.local")
DEV_PATIENT_PASSWORD = os.environ.get("OPENRX_DEV_PATIENT_PASSWORD", "password123")
DEV_PATIENT_NAME = os.environ.get("OPENRX_DEV_PATIENT_NAME", "Dev Patient")


def _dev_patient_email() -> str:
    return os.environ.get("OPENRX_DEV_PATIENT_EMAIL", "dev@openrx.local")


def _dev_patient_password() -> str:
    return os.environ.get("OPENRX_DEV_PATIENT_PASSWORD", "password123")


def _dev_patient_name() -> str:
    return os.environ.get("OPENRX_DEV_PATIENT_NAME", "Dev Patient")


class AuthError(Exception):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    init_patient_auth_db(conn)
    return conn


def init_patient_auth_db(conn: sqlite3.Connection | None = None) -> None:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS patient_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT,
                password_hash TEXT,
                password_salt TEXT,
                email_verified_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS patient_oauth_identities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                provider_subject TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(provider, provider_subject),
                FOREIGN KEY (patient_id) REFERENCES patient_accounts(id)
            );

            CREATE TABLE IF NOT EXISTS patient_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (patient_id) REFERENCES patient_accounts(id)
            );

            CREATE INDEX IF NOT EXISTS idx_patient_oauth_identities_patient
                ON patient_oauth_identities(patient_id);
            CREATE INDEX IF NOT EXISTS idx_patient_sessions_patient
                ON patient_sessions(patient_id);
            """
        )
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(patient_accounts)").fetchall()
        }
        for column in ("password_hash", "password_salt"):
            if column not in columns:
                conn.execute(f"ALTER TABLE patient_accounts ADD COLUMN {column} TEXT")
        conn.commit()
    finally:
        if owns:
            conn.close()


def _normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if not _EMAIL_RE.match(value):
        raise AuthError("Enter a valid email address.")
    return value


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _validate_password(password: str) -> None:
    if len(password or "") < PASSWORD_MIN_LENGTH:
        raise AuthError(f"Password must be at least {PASSWORD_MIN_LENGTH} characters.")


def _hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    if salt is None:
        salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return digest.hex(), salt.hex()


def _verify_password(password: str, password_hash: str, password_salt: str) -> bool:
    candidate, _ = _hash_password(password, bytes.fromhex(password_salt))
    return secrets.compare_digest(candidate, password_hash)


def _new_token() -> str:
    return secrets.token_urlsafe(32)


def _patient_payload(row: sqlite3.Row) -> dict:
    return {
        "email": row["email"],
        "name": row["display_name"],
        "verified": bool(row["email_verified_at"]),
    }


def oauth_config() -> dict:
    google_enabled = bool(GOOGLE_CLIENT_ID)
    apple_enabled = bool(APPLE_CLIENT_ID)
    config = {
        "google_client_id": GOOGLE_CLIENT_ID or None,
        "apple_client_id": APPLE_CLIENT_ID or None,
        "google_enabled": google_enabled or _DEV_MODE,
        "apple_enabled": apple_enabled or _DEV_MODE,
        "dev_oauth": _DEV_MODE,
    }
    if _DEV_MODE:
        config["dev_account"] = {
            "email": _dev_patient_email(),
            "password": _dev_patient_password(),
            "name": _dev_patient_name(),
        }
    return config


def _issue_session(conn: sqlite3.Connection, *, patient_id: int) -> str:
    session_token = _new_token()
    now = _utcnow()
    conn.execute(
        """
        INSERT INTO patient_sessions (patient_id, token_hash, expires_at, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (patient_id, _hash_token(session_token), _iso(now + SESSION_TTL), _iso(now)),
    )
    return session_token


def register(*, email: str, password: str, name: str | None = None) -> dict:
    """Create an email/password patient account and sign it in."""
    normalized_email = _normalize_email(email)
    _validate_password(password)
    display_name = str(name or "").strip()[:120] or None
    password_hash, password_salt = _hash_password(password)
    now = _iso(_utcnow())

    with _connect() as conn:
        existing = conn.execute(
            "SELECT id FROM patient_accounts WHERE email = ?",
            (normalized_email,),
        ).fetchone()
        if existing:
            raise AuthError("An account with this email already exists.", status_code=409)
        cursor = conn.execute(
            """
            INSERT INTO patient_accounts (
                email, display_name, password_hash, password_salt,
                email_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                normalized_email,
                display_name,
                password_hash,
                password_salt,
                now,
                now,
                now,
            ),
        )
        patient_id = int(cursor.lastrowid)
        session_token = _issue_session(conn, patient_id=patient_id)
        row = conn.execute(
            "SELECT * FROM patient_accounts WHERE id = ?",
            (patient_id,),
        ).fetchone()
        conn.commit()

    return {
        "ok": True,
        "session_token": session_token,
        "patient": _patient_payload(row),
        "method": "email",
    }


def email_login(*, email: str, password: str) -> dict:
    """Sign in an email/password patient account."""
    normalized_email = _normalize_email(email)
    if not password:
        raise AuthError("Password is required.")

    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM patient_accounts WHERE email = ?",
            (normalized_email,),
        ).fetchone()
        if (
            not row
            or not row["password_hash"]
            or not row["password_salt"]
            or not _verify_password(password, row["password_hash"], row["password_salt"])
        ):
            raise AuthError("Invalid email or password.", status_code=401)
        session_token = _issue_session(conn, patient_id=int(row["id"]))
        conn.commit()

    return {
        "ok": True,
        "session_token": session_token,
        "patient": _patient_payload(row),
        "method": "email",
    }


def _find_or_create_oauth_patient(
    conn: sqlite3.Connection,
    *,
    provider: str,
    subject: str,
    email: str,
    name: str | None,
) -> sqlite3.Row:
    identity = conn.execute(
        """
        SELECT a.*
        FROM patient_oauth_identities i
        JOIN patient_accounts a ON a.id = i.patient_id
        WHERE i.provider = ? AND i.provider_subject = ?
        """,
        (provider, subject),
    ).fetchone()
    if identity:
        return identity

    now = _iso(_utcnow())
    normalized_email = _normalize_email(email)
    account = conn.execute(
        "SELECT * FROM patient_accounts WHERE email = ?",
        (normalized_email,),
    ).fetchone()
    if account:
        patient_id = account["id"]
        if name and not account["display_name"]:
            conn.execute(
                "UPDATE patient_accounts SET display_name = ?, updated_at = ? WHERE id = ?",
                (name, now, patient_id),
            )
    else:
        cursor = conn.execute(
            """
            INSERT INTO patient_accounts (
                email, display_name, email_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (normalized_email, name, now, now, now),
        )
        patient_id = cursor.lastrowid

    conn.execute(
        """
        INSERT INTO patient_oauth_identities (patient_id, provider, provider_subject, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (patient_id, provider, subject, now),
    )
    return conn.execute(
        "SELECT * FROM patient_accounts WHERE id = ?",
        (patient_id,),
    ).fetchone()


def oauth_login(*, provider: str, id_token: str, name: str | None = None) -> dict:
    clean_provider = (provider or "").strip().lower()
    if clean_provider not in _SUPPORTED_PROVIDERS:
        raise AuthError("Unsupported sign-in provider.")

    try:
        if clean_provider == "google":
            profile = verify_google_id_token(id_token)
        else:
            profile = verify_apple_id_token(id_token)
            if name and not profile.get("name"):
                profile["name"] = name.strip() or None
    except OAuthVerificationError as exc:
        raise AuthError(str(exc), status_code=exc.status_code) from exc

    with _connect() as conn:
        row = _find_or_create_oauth_patient(
            conn,
            provider=clean_provider,
            subject=profile["subject"],
            email=profile["email"],
            name=profile.get("name"),
        )
        session_token = _issue_session(conn, patient_id=row["id"])
        conn.commit()

    patient = _patient_payload(row)
    patient["verified"] = True
    return {
        "ok": True,
        "session_token": session_token,
        "patient": patient,
        "method": clean_provider,
    }


def dev_oauth_login(*, provider: str) -> dict:
    if not _DEV_MODE:
        raise AuthError("Dev sign-in is not available.", status_code=404)

    clean_provider = (provider or "").strip().lower()
    if clean_provider not in _DEV_OAUTH_PROVIDERS:
        raise AuthError("Unsupported sign-in provider.")

    if clean_provider == "patient":
        email = _dev_patient_email()
        subject = "dev-patient"
        display_name = _dev_patient_name()
    else:
        email = f"dev-{clean_provider}@openrx.local"
        subject = f"dev-{clean_provider}"
        display_name = "Dev Google User" if clean_provider == "google" else "Dev Apple User"

    with _connect() as conn:
        row = _find_or_create_oauth_patient(
            conn,
            provider=clean_provider,
            subject=subject,
            email=email,
            name=display_name,
        )
        session_token = _issue_session(conn, patient_id=row["id"])
        conn.commit()

    patient = _patient_payload(row)
    patient["verified"] = True
    return {
        "ok": True,
        "session_token": session_token,
        "patient": patient,
        "method": clean_provider,
    }


def validate_session(token: str | None) -> dict | None:
    clean = (token or "").strip()
    if not clean:
        return None

    token_hash = _hash_token(clean)
    now = _utcnow()

    with _connect() as conn:
        row = conn.execute(
            """
            SELECT s.expires_at, a.*
            FROM patient_sessions s
            JOIN patient_accounts a ON a.id = s.patient_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row:
            return None
        if datetime.fromisoformat(row["expires_at"]) < now:
            conn.execute("DELETE FROM patient_sessions WHERE token_hash = ?", (token_hash,))
            conn.commit()
            return None

    patient = _patient_payload(row)
    patient["verified"] = bool(row["email_verified_at"])
    return patient


def resolve_patient_id(token: str | None) -> int:
    """Return the authenticated patient id or raise AuthError."""
    clean = (token or "").strip()
    if not clean:
        raise AuthError("Not signed in.", status_code=401)

    token_hash = _hash_token(clean)
    now = _utcnow()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT s.expires_at, s.patient_id
            FROM patient_sessions s
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row:
            raise AuthError("Not signed in.", status_code=401)
        if datetime.fromisoformat(row["expires_at"]) < now:
            conn.execute("DELETE FROM patient_sessions WHERE token_hash = ?", (token_hash,))
            conn.commit()
            raise AuthError("Session expired.", status_code=401)
        return int(row["patient_id"])


def resolve_patient_account(token: str | None) -> dict:
    """Return the authenticated patient identity needed for an authorized handoff."""
    patient_id = resolve_patient_id(token)
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM patient_accounts WHERE id = ?",
            (patient_id,),
        ).fetchone()
    if not row:
        raise AuthError("Patient account not found.", status_code=404)
    return {
        "id": patient_id,
        "email": row["email"],
        "name": row["display_name"] or "OpenRx patient",
        "verified": bool(row["email_verified_at"]),
    }


def logout(token: str | None) -> dict:
    clean = (token or "").strip()
    if not clean:
        return {"ok": True}
    with _connect() as conn:
        conn.execute("DELETE FROM patient_sessions WHERE token_hash = ?", (_hash_token(clean),))
        conn.commit()
    return {"ok": True}
