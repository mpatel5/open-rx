"""Clinician account registration, email verification, login, and password recovery."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.services.identity.auth_email import (
    password_reset_email_url,
    send_auth_email,
    verification_email_url,
)
from backend.services.identity.nppes import lookup_npi, normalize_npi

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DB = _REPO_ROOT / "data" / "clinician_accounts.db"


def _db_path() -> Path:
    return Path(os.environ.get("OPENRX_CLINICIAN_AUTH_DB", str(_DEFAULT_DB)))

EMAIL_VERIFY_TTL = timedelta(hours=48)
PASSWORD_RESET_TTL = timedelta(hours=1)
SESSION_TTL = timedelta(days=30)
PASSWORD_MIN_LENGTH = 8
_PBKDF2_ITERATIONS = 600_000

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DEV_MODE = os.environ.get("OPENRX_AUTH_DEV_MODE", "1") == "1"
DEV_CLINICIAN_EMAIL = os.environ.get("OPENRX_DEV_CLINICIAN_EMAIL", "dev@openrx.local")
DEV_CLINICIAN_PASSWORD = os.environ.get("OPENRX_DEV_CLINICIAN_PASSWORD", "password123")
DEV_NPI = os.environ.get("OPENRX_DEV_NPI", "1000000001")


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
    init_clinician_auth_db(conn)
    return conn


def init_clinician_auth_db(conn: sqlite3.Connection | None = None) -> None:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS clinician_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                npi TEXT NOT NULL,
                provider_name TEXT,
                provider_credential TEXT,
                provider_taxonomy TEXT,
                email_verified_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS clinician_auth_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                clinician_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                purpose TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (clinician_id) REFERENCES clinician_accounts(id)
            );

            CREATE TABLE IF NOT EXISTS clinician_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                clinician_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (clinician_id) REFERENCES clinician_accounts(id)
            );

            CREATE INDEX IF NOT EXISTS idx_clinician_auth_tokens_clinician
                ON clinician_auth_tokens(clinician_id);
            CREATE INDEX IF NOT EXISTS idx_clinician_sessions_clinician
                ON clinician_sessions(clinician_id);
            """
        )
        conn.commit()
        _seed_dev_clinician_account(conn)
    finally:
        if owns:
            conn.close()


def _dev_npi_result(clean: str) -> dict | None:
    if not _DEV_MODE or clean != normalize_npi(DEV_NPI):
        return None
    return {
        "verified": True,
        "npi": clean,
        "name": "Alice Smith",
        "credential": "MD",
        "taxonomy": "Internal Medicine",
        "error": None,
    }


def _seed_dev_clinician_account(conn: sqlite3.Connection) -> None:
    """Create a pre-verified local dev account when email delivery is not configured."""
    if not _DEV_MODE:
        return

    existing = conn.execute(
        "SELECT id FROM clinician_accounts WHERE email = ?",
        (DEV_CLINICIAN_EMAIL,),
    ).fetchone()
    if existing:
        return

    npi_result = _dev_npi_result(normalize_npi(DEV_NPI) or "")
    if not npi_result:
        return

    password_hash, password_salt = _hash_password(DEV_CLINICIAN_PASSWORD)
    now = _iso(_utcnow())
    conn.execute(
        """
        INSERT INTO clinician_accounts (
            email, password_hash, password_salt, npi,
            provider_name, provider_credential, provider_taxonomy,
            email_verified_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            DEV_CLINICIAN_EMAIL,
            password_hash,
            password_salt,
            npi_result["npi"],
            npi_result.get("name"),
            npi_result.get("credential"),
            npi_result.get("taxonomy"),
            now,
            now,
            now,
        ),
    )
    conn.commit()


def get_dev_auth_info() -> dict | None:
    if not _DEV_MODE:
        return None
    return {
        "auto_verify_registrations": True,
        "dev_account": {
            "email": DEV_CLINICIAN_EMAIL,
            "password": DEV_CLINICIAN_PASSWORD,
            "npi": DEV_NPI,
        },
    }


def _normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if not _EMAIL_RE.match(value):
        raise AuthError("Enter a valid email address.")
    return value


def _validate_password(password: str) -> None:
    if len(password or "") < PASSWORD_MIN_LENGTH:
        raise AuthError(f"Password must be at least {PASSWORD_MIN_LENGTH} characters.")


def _hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    if salt is None:
        salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return digest.hex(), salt.hex()


def _verify_password(password: str, password_hash: str, password_salt: str) -> bool:
    candidate, _ = _hash_password(password, bytes.fromhex(password_salt))
    return secrets.compare_digest(candidate, password_hash)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_token() -> str:
    return secrets.token_urlsafe(32)


def _store_auth_token(conn: sqlite3.Connection, *, clinician_id: int, purpose: str, ttl: timedelta) -> str:
    token = _new_token()
    now = _utcnow()
    conn.execute(
        """
        INSERT INTO clinician_auth_tokens (clinician_id, token_hash, purpose, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (clinician_id, _hash_token(token), purpose, _iso(now + ttl), _iso(now)),
    )
    return token


def _provider_payload(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "npi": row["npi"],
        "name": row["provider_name"],
        "credential": row["provider_credential"],
        "taxonomy": row["provider_taxonomy"],
        "verified": bool(row["email_verified_at"]),
    }


def _directory_payload(row: sqlite3.Row) -> dict:
    """Public clinician fields safe to show in the patient directory."""
    return {
        "id": int(row["id"]),
        "name": row["provider_name"] or "OpenRx clinician",
        "credential": row["provider_credential"],
        "taxonomy": row["provider_taxonomy"],
    }


def list_verified_clinicians(*, query: str = "", limit: int = 25) -> list[dict]:
    """Return one verified directory entry per NPI without exposing private data.

    Local development seeds a clinician account so the app works out of the
    box. When someone registers that same test NPI, prefer their real account
    instead of showing two visually identical clinicians to patients.
    """
    clean_query = str(query or "").strip().lower()
    safe_limit = max(1, min(int(limit), 50))
    with _connect() as conn:
        rows = conn.execute(
            """
            WITH ranked AS (
                SELECT
                    id,
                    provider_name,
                    provider_credential,
                    provider_taxonomy,
                    ROW_NUMBER() OVER (
                        PARTITION BY npi
                        ORDER BY
                            CASE WHEN LOWER(email) = LOWER(?) THEN 1 ELSE 0 END,
                            id DESC
                    ) AS npi_rank
                FROM clinician_accounts
                WHERE email_verified_at IS NOT NULL
                  AND (
                    ? = ''
                    OR LOWER(COALESCE(provider_name, '')) LIKE ?
                    OR LOWER(COALESCE(provider_credential, '')) LIKE ?
                    OR LOWER(COALESCE(provider_taxonomy, '')) LIKE ?
                  )
            )
            SELECT id, provider_name, provider_credential, provider_taxonomy
            FROM ranked
            WHERE npi_rank = 1
            ORDER BY LOWER(COALESCE(provider_name, '')), id
            LIMIT ?
            """,
            (
                DEV_CLINICIAN_EMAIL,
                clean_query,
                f"%{clean_query}%",
                f"%{clean_query}%",
                f"%{clean_query}%",
                safe_limit,
            ),
        ).fetchall()
    return [_directory_payload(row) for row in rows]


def get_verified_clinician(clinician_id: int) -> dict:
    """Resolve a verified directory clinician or raise a safe not-found error."""
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT id, provider_name, provider_credential, provider_taxonomy
            FROM clinician_accounts
            WHERE id = ? AND email_verified_at IS NOT NULL
            """,
            (int(clinician_id),),
        ).fetchone()
    if not row:
        raise AuthError("Clinician not found.", status_code=404)
    return _directory_payload(row)


def _require_verified_npi(npi: str) -> dict:
    clean = normalize_npi(npi)
    if not clean:
        raise AuthError("NPI must be exactly 10 digits.")
    dev_result = _dev_npi_result(clean)
    if dev_result:
        return dev_result
    result = lookup_npi(clean)
    if not result.get("verified"):
        raise AuthError(result.get("error") or "No matching provider found in NPPES.")
    return result


def register_clinician(*, email: str, password: str, npi: str) -> dict:
    normalized_email = _normalize_email(email)
    _validate_password(password)
    npi_result = _require_verified_npi(npi)

    password_hash, password_salt = _hash_password(password)
    now = _iso(_utcnow())

    with _connect() as conn:
        existing = conn.execute(
            "SELECT id, email_verified_at FROM clinician_accounts WHERE email = ?",
            (normalized_email,),
        ).fetchone()
        if existing:
            if existing["email_verified_at"]:
                raise AuthError("An account with this email already exists.", status_code=409)
            raise AuthError(
                "An account with this email is awaiting verification. Check your inbox or request a new link.",
                status_code=409,
            )

        cursor = conn.execute(
            """
            INSERT INTO clinician_accounts (
                email, password_hash, password_salt, npi,
                provider_name, provider_credential, provider_taxonomy,
                email_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                normalized_email,
                password_hash,
                password_salt,
                npi_result["npi"],
                npi_result.get("name"),
                npi_result.get("credential"),
                npi_result.get("taxonomy"),
                now if _DEV_MODE else None,
                now,
                now,
            ),
        )
        clinician_id = cursor.lastrowid
        token = None
        if not _DEV_MODE:
            token = _store_auth_token(
                conn, clinician_id=clinician_id, purpose="email_verify", ttl=EMAIL_VERIFY_TTL
            )
        conn.commit()

    if _DEV_MODE:
        return {
            "ok": True,
            "message": "Account created. You can sign in now.",
            "email": normalized_email,
            "dev_auto_verified": True,
        }

    action_url = verification_email_url(token)
    send_auth_email(
        to=normalized_email,
        subject="Verify your OpenRx clinician account",
        body_text="Thanks for registering. Click the link below to verify your email and activate your account.",
        action_url=action_url,
    )

    payload = {
        "ok": True,
        "message": "Registration received. Check your email to verify your account before signing in.",
        "email": normalized_email,
    }
    if _DEV_MODE:
        payload["dev_verify_url"] = action_url
    return payload


def verify_email(token: str) -> dict:
    clean = (token or "").strip()
    if not clean:
        raise AuthError("Verification token is required.")

    token_hash = _hash_token(clean)
    now = _utcnow()

    with _connect() as conn:
        row = conn.execute(
            """
            SELECT t.id AS token_id, t.expires_at, t.used_at, t.purpose, a.*
            FROM clinician_auth_tokens t
            JOIN clinician_accounts a ON a.id = t.clinician_id
            WHERE t.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row or row["purpose"] != "email_verify":
            raise AuthError("Invalid or expired verification link.", status_code=400)
        if row["used_at"]:
            raise AuthError("This verification link has already been used.", status_code=400)
        if datetime.fromisoformat(row["expires_at"]) < now:
            raise AuthError("This verification link has expired.", status_code=400)

        verified_at = _iso(now)
        conn.execute(
            "UPDATE clinician_accounts SET email_verified_at = ?, updated_at = ? WHERE id = ?",
            (verified_at, verified_at, row["id"]),
        )
        conn.execute(
            "UPDATE clinician_auth_tokens SET used_at = ? WHERE id = ?",
            (verified_at, row["token_id"]),
        )
        conn.commit()

    return {
        "ok": True,
        "message": "Email verified. You can now sign in.",
        "email": row["email"],
    }


def login(*, email: str, password: str) -> dict:
    normalized_email = _normalize_email(email)
    if not password:
        raise AuthError("Password is required.")

    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_accounts WHERE email = ?",
            (normalized_email,),
        ).fetchone()
        if not row or not _verify_password(password, row["password_hash"], row["password_salt"]):
            raise AuthError("Invalid email or password.", status_code=401)

        if not row["email_verified_at"]:
            raise AuthError(
                "Your account is not active yet. Verify your email before signing in.",
                status_code=403,
            )

        session_token = _new_token()
        now = _utcnow()
        conn.execute(
            """
            INSERT INTO clinician_sessions (clinician_id, token_hash, expires_at, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (row["id"], _hash_token(session_token), _iso(now + SESSION_TTL), _iso(now)),
        )
        conn.commit()

    provider = _provider_payload(row)
    provider["verified"] = True
    return {
        "ok": True,
        "session_token": session_token,
        "provider": provider,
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
            FROM clinician_sessions s
            JOIN clinician_accounts a ON a.id = s.clinician_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row:
            return None
        if datetime.fromisoformat(row["expires_at"]) < now:
            conn.execute("DELETE FROM clinician_sessions WHERE token_hash = ?", (token_hash,))
            conn.commit()
            return None
        if not row["email_verified_at"]:
            return None

    provider = _provider_payload(row)
    provider["verified"] = True
    return provider


def logout(token: str | None) -> dict:
    clean = (token or "").strip()
    if not clean:
        return {"ok": True}
    with _connect() as conn:
        conn.execute("DELETE FROM clinician_sessions WHERE token_hash = ?", (_hash_token(clean),))
        conn.commit()
    return {"ok": True}


def request_password_reset(*, email: str, npi: str) -> dict:
    """Always return a generic success message to avoid account enumeration."""
    generic = {
        "ok": True,
        "message": (
            "If an active account matches that email and NPI, "
            "a password reset link has been sent to the verified email address."
        ),
    }

    try:
        normalized_email = _normalize_email(email)
        clean_npi = normalize_npi(npi)
    except AuthError:
        return generic

    if not clean_npi:
        return generic

    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM clinician_accounts WHERE email = ? AND npi = ?",
            (normalized_email, clean_npi),
        ).fetchone()
        if not row or not row["email_verified_at"]:
            return generic

        token = _store_auth_token(
            conn,
            clinician_id=row["id"],
            purpose="password_reset",
            ttl=PASSWORD_RESET_TTL,
        )
        conn.commit()

    action_url = password_reset_email_url(token)
    send_auth_email(
        to=row["email"],
        subject="Reset your OpenRx clinician password",
        body_text="Use the link below to choose a new password for your clinician account.",
        action_url=action_url,
    )

    payload = dict(generic)
    if _DEV_MODE:
        payload["dev_reset_url"] = action_url
    return payload


def reset_password(*, token: str, password: str) -> dict:
    clean = (token or "").strip()
    _validate_password(password)
    if not clean:
        raise AuthError("Reset token is required.")

    token_hash = _hash_token(clean)
    password_hash, password_salt = _hash_password(password)
    now = _utcnow()

    with _connect() as conn:
        row = conn.execute(
            """
            SELECT t.id AS token_id, t.expires_at, t.used_at, t.purpose, t.clinician_id
            FROM clinician_auth_tokens t
            WHERE t.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row or row["purpose"] != "password_reset":
            raise AuthError("Invalid or expired reset link.", status_code=400)
        if row["used_at"]:
            raise AuthError("This reset link has already been used.", status_code=400)
        if datetime.fromisoformat(row["expires_at"]) < now:
            raise AuthError("This reset link has expired.", status_code=400)

        updated_at = _iso(now)
        conn.execute(
            """
            UPDATE clinician_accounts
            SET password_hash = ?, password_salt = ?, updated_at = ?
            WHERE id = ?
            """,
            (password_hash, password_salt, updated_at, row["clinician_id"]),
        )
        conn.execute(
            "UPDATE clinician_auth_tokens SET used_at = ? WHERE id = ?",
            (updated_at, row["token_id"]),
        )
        conn.execute(
            "DELETE FROM clinician_sessions WHERE clinician_id = ?",
            (row["clinician_id"],),
        )
        conn.commit()

    return {"ok": True, "message": "Password updated. You can now sign in with your new password."}
