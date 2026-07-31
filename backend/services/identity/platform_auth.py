"""Unified OpenRx platform authentication with cookie-backed sessions."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.services.identity.auth_email import (
    platform_password_reset_email_url,
    platform_verification_email_url,
    send_auth_email,
)
from backend.services.identity.oauth_tokens import (
    GOOGLE_CLIENT_ID,
    OAuthVerificationError,
    verify_google_id_token,
    verify_microsoft_id_token,
)
from backend.services.identity.platform_rate_limit import check_rate_limit, reset_rate_limit
from backend.services.identity.platform_rbac import (
    KNOWLEDGE_ROLES,
    validate_role,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DB = _REPO_ROOT / "data" / "platform_accounts.db"

EMAIL_VERIFY_TTL = timedelta(hours=48)
PASSWORD_RESET_TTL = timedelta(hours=1)
SESSION_TTL = timedelta(days=30)
PASSWORD_MIN_LENGTH = 8
_PBKDF2_ITERATIONS = 600_000

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DEV_MODE = os.environ.get("OPENRX_AUTH_DEV_MODE", "1") == "1"
_SUPPORTED_OAUTH_PROVIDERS = {"google", "microsoft"}
_DEV_OAUTH_PROVIDERS = _SUPPORTED_OAUTH_PROVIDERS | {"platform"}

DEV_PLATFORM_EMAIL = os.environ.get("OPENRX_DEV_PLATFORM_EMAIL", "dev-platform@openrx.local")
DEV_PLATFORM_PASSWORD = os.environ.get("OPENRX_DEV_PLATFORM_PASSWORD", "password123")
DEV_PLATFORM_NAME = os.environ.get("OPENRX_DEV_PLATFORM_NAME", "Dev Platform User")


def _dev_platform_email() -> str:
    return os.environ.get("OPENRX_DEV_PLATFORM_EMAIL", DEV_PLATFORM_EMAIL)


def _dev_platform_password() -> str:
    return os.environ.get("OPENRX_DEV_PLATFORM_PASSWORD", DEV_PLATFORM_PASSWORD)


def _dev_platform_name() -> str:
    return os.environ.get("OPENRX_DEV_PLATFORM_NAME", DEV_PLATFORM_NAME)


class PlatformAuthError(Exception):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _db_path() -> Path:
    return Path(os.environ.get("OPENRX_PLATFORM_AUTH_DB", str(_DEFAULT_DB)))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    init_platform_auth_db(conn)
    return conn


def init_platform_auth_db(conn: sqlite3.Connection | None = None) -> None:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS platform_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT,
                email_verified_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS platform_credentials (
                account_id INTEGER PRIMARY KEY,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                FOREIGN KEY (account_id) REFERENCES platform_accounts(id)
            );

            CREATE TABLE IF NOT EXISTS platform_oauth_identities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                provider_subject TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(provider, provider_subject),
                FOREIGN KEY (account_id) REFERENCES platform_accounts(id)
            );

            CREATE TABLE IF NOT EXISTS platform_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (account_id) REFERENCES platform_accounts(id)
            );

            CREATE TABLE IF NOT EXISTS platform_auth_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                purpose TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (account_id) REFERENCES platform_accounts(id)
            );

            CREATE INDEX IF NOT EXISTS idx_platform_oauth_account
                ON platform_oauth_identities(account_id);
            CREATE INDEX IF NOT EXISTS idx_platform_sessions_account
                ON platform_sessions(account_id);
            CREATE INDEX IF NOT EXISTS idx_platform_auth_tokens_account
                ON platform_auth_tokens(account_id);

            CREATE TABLE IF NOT EXISTS platform_account_roles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                assigned_at TEXT NOT NULL,
                assigned_by TEXT,
                UNIQUE(account_id, role),
                FOREIGN KEY (account_id) REFERENCES platform_accounts(id)
            );

            CREATE INDEX IF NOT EXISTS idx_platform_account_roles_account
                ON platform_account_roles(account_id);
            """
        )
        conn.commit()
        _seed_dev_platform_account(conn)
    finally:
        if owns:
            conn.close()


def _seed_dev_platform_account(conn: sqlite3.Connection) -> None:
    if not _DEV_MODE:
        return
    existing = conn.execute(
        "SELECT id FROM platform_accounts WHERE email = ?",
        (_dev_platform_email(),),
    ).fetchone()
    if existing:
        assign_role(
            existing["id"],
            "knowledge_admin",
            assigned_by="dev_seed",
            conn=conn,
        )
        return

    password_hash, password_salt = _hash_password(_dev_platform_password())
    now = _iso(_utcnow())
    cursor = conn.execute(
        """
        INSERT INTO platform_accounts (
            email, display_name, email_verified_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (_dev_platform_email(), _dev_platform_name(), now, now, now),
    )
    conn.execute(
        """
        INSERT INTO platform_credentials (account_id, password_hash, password_salt)
        VALUES (?, ?, ?)
        """,
        (cursor.lastrowid, password_hash, password_salt),
    )
    assign_role(
        cursor.lastrowid,
        "knowledge_admin",
        assigned_by="dev_seed",
        conn=conn,
    )
    conn.commit()


def get_dev_auth_info() -> dict | None:
    if not _DEV_MODE:
        return None
    return {
        "dev_account": {
            "email": _dev_platform_email(),
            "password": _dev_platform_password(),
            "name": _dev_platform_name(),
        },
    }


def oauth_config() -> dict:
    google_enabled = bool(GOOGLE_CLIENT_ID) or _DEV_MODE
    microsoft_client_id = os.environ.get("OPENRX_MICROSOFT_CLIENT_ID", "").strip()
    microsoft_enabled = bool(microsoft_client_id) or _DEV_MODE
    config = {
        "google_client_id": GOOGLE_CLIENT_ID or None,
        "microsoft_client_id": microsoft_client_id or None,
        "google_enabled": google_enabled,
        "microsoft_enabled": microsoft_enabled,
        "dev_oauth": _DEV_MODE,
    }
    dev_info = get_dev_auth_info()
    if dev_info:
        config.update(dev_info)
    return config


def _normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if not _EMAIL_RE.match(value):
        raise PlatformAuthError("Enter a valid email address.")
    return value


def _validate_password(password: str) -> None:
    if len(password or "") < PASSWORD_MIN_LENGTH:
        raise PlatformAuthError(f"Password must be at least {PASSWORD_MIN_LENGTH} characters.")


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


def list_account_roles(account_id: int, conn: sqlite3.Connection | None = None) -> list[str]:
    owns = conn is None
    if owns:
        conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT role
            FROM platform_account_roles
            WHERE account_id = ?
            ORDER BY role
            """,
            (account_id,),
        ).fetchall()
        return [row["role"] for row in rows]
    finally:
        if owns:
            conn.close()


def _remove_knowledge_roles(conn: sqlite3.Connection, account_id: int) -> None:
    placeholders = ",".join("?" for _ in KNOWLEDGE_ROLES)
    conn.execute(
        f"DELETE FROM platform_account_roles WHERE account_id = ? AND role IN ({placeholders})",
        (account_id, *sorted(KNOWLEDGE_ROLES)),
    )


def assign_role(
    account_id: int,
    role: str,
    *,
    assigned_by: str | None = None,
    conn: sqlite3.Connection | None = None,
) -> list[str]:
    try:
        clean_role = validate_role(role)
    except ValueError as exc:
        raise PlatformAuthError(str(exc), status_code=400) from exc

    owns = conn is None
    if owns:
        conn = _connect()
    try:
        account = conn.execute(
            "SELECT id FROM platform_accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        if not account:
            raise PlatformAuthError("Account not found.", status_code=404)

        now = _iso(_utcnow())
        conn.execute(
            """
            INSERT OR IGNORE INTO platform_account_roles (account_id, role, assigned_at, assigned_by)
            VALUES (?, ?, ?, ?)
            """,
            (account_id, clean_role, now, assigned_by),
        )
        if clean_role == "patient":
            _remove_knowledge_roles(conn, account_id)
        conn.commit()
        return list_account_roles(account_id, conn=conn)
    finally:
        if owns:
            conn.close()


def remove_role(
    account_id: int,
    role: str,
    *,
    conn: sqlite3.Connection | None = None,
) -> list[str]:
    try:
        clean_role = validate_role(role)
    except ValueError as exc:
        raise PlatformAuthError(str(exc), status_code=400) from exc

    owns = conn is None
    if owns:
        conn = _connect()
    try:
        conn.execute(
            "DELETE FROM platform_account_roles WHERE account_id = ? AND role = ?",
            (account_id, clean_role),
        )
        conn.commit()
        return list_account_roles(account_id, conn=conn)
    finally:
        if owns:
            conn.close()


def account_id_for_email(email: str) -> int | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT id FROM platform_accounts WHERE email = ?",
            (email.strip().lower(),),
        ).fetchone()
        return row["id"] if row else None


def _user_payload(row: sqlite3.Row, *, conn: sqlite3.Connection | None = None) -> dict:
    account_id = row["id"]
    roles = list_account_roles(account_id, conn=conn) if conn else list_account_roles(account_id)
    return {
        "id": account_id,
        "email": row["email"],
        "name": row["display_name"],
        "verified": bool(row["email_verified_at"]),
        "roles": roles,
    }


def _store_auth_token(conn: sqlite3.Connection, *, account_id: int, purpose: str, ttl: timedelta) -> str:
    token = _new_token()
    now = _utcnow()
    conn.execute(
        """
        INSERT INTO platform_auth_tokens (account_id, token_hash, purpose, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (account_id, _hash_token(token), purpose, _iso(now + ttl), _iso(now)),
    )
    return token


def _issue_session(conn: sqlite3.Connection, *, account_id: int) -> str:
    session_token = _new_token()
    now = _utcnow()
    conn.execute(
        """
        INSERT INTO platform_sessions (account_id, token_hash, expires_at, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (account_id, _hash_token(session_token), _iso(now + SESSION_TTL), _iso(now)),
    )
    return session_token


def _revoke_account_sessions(conn: sqlite3.Connection, account_id: int) -> None:
    conn.execute("DELETE FROM platform_sessions WHERE account_id = ?", (account_id,))


def _find_or_create_oauth_account(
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
        FROM platform_oauth_identities i
        JOIN platform_accounts a ON a.id = i.account_id
        WHERE i.provider = ? AND i.provider_subject = ?
        """,
        (provider, subject),
    ).fetchone()
    if identity:
        return identity

    now = _iso(_utcnow())
    normalized_email = _normalize_email(email)
    account = conn.execute(
        "SELECT * FROM platform_accounts WHERE email = ?",
        (normalized_email,),
    ).fetchone()
    if account:
        account_id = account["id"]
        if name and not account["display_name"]:
            conn.execute(
                "UPDATE platform_accounts SET display_name = ?, updated_at = ? WHERE id = ?",
                (name, now, account_id),
            )
        if not account["email_verified_at"]:
            conn.execute(
                "UPDATE platform_accounts SET email_verified_at = ?, updated_at = ? WHERE id = ?",
                (now, now, account_id),
            )
    else:
        cursor = conn.execute(
            """
            INSERT INTO platform_accounts (
                email, display_name, email_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (normalized_email, name, now, now, now),
        )
        account_id = cursor.lastrowid

    conn.execute(
        """
        INSERT INTO platform_oauth_identities (account_id, provider, provider_subject, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (account_id, provider, subject, now),
    )
    return conn.execute(
        "SELECT * FROM platform_accounts WHERE id = ?",
        (account_id,),
    ).fetchone()


def oauth_login(*, provider: str, id_token: str, name: str | None = None) -> tuple[str, dict]:
    clean_provider = (provider or "").strip().lower()
    if clean_provider not in _SUPPORTED_OAUTH_PROVIDERS:
        raise PlatformAuthError("Unsupported sign-in provider.")

    rate_key = f"oauth:{clean_provider}"
    check_rate_limit(rate_key)

    try:
        if clean_provider == "google":
            profile = verify_google_id_token(id_token)
        else:
            profile = verify_microsoft_id_token(id_token)
            if name and not profile.get("name"):
                profile["name"] = name.strip() or None
    except OAuthVerificationError as exc:
        raise PlatformAuthError(str(exc), status_code=exc.status_code) from exc

    with _connect() as conn:
        row = _find_or_create_oauth_account(
            conn,
            provider=clean_provider,
            subject=profile["subject"],
            email=profile["email"],
            name=profile.get("name"),
        )
        session_token = _issue_session(conn, account_id=row["id"])
        conn.commit()
        user = _user_payload(row, conn=conn)

    user["verified"] = True
    reset_rate_limit(rate_key)
    return session_token, {"ok": True, "user": user, "method": clean_provider}


def dev_oauth_login(*, provider: str) -> tuple[str, dict]:
    if not _DEV_MODE:
        raise PlatformAuthError("Dev sign-in is not available.", status_code=404)

    clean_provider = (provider or "").strip().lower()
    if clean_provider not in _DEV_OAUTH_PROVIDERS:
        raise PlatformAuthError("Unsupported sign-in provider.")

    if clean_provider == "platform":
        email = _dev_platform_email()
        subject = "dev-platform"
        display_name = _dev_platform_name()
        oauth_provider = "google"
    else:
        email = f"dev-{clean_provider}@openrx.local"
        subject = f"dev-{clean_provider}"
        display_name = (
            "Dev Google User"
            if clean_provider == "google"
            else "Dev Microsoft User"
        )
        oauth_provider = clean_provider

    with _connect() as conn:
        row = _find_or_create_oauth_account(
            conn,
            provider=oauth_provider,
            subject=subject,
            email=email,
            name=display_name,
        )
        session_token = _issue_session(conn, account_id=row["id"])
        conn.commit()
        user = _user_payload(row, conn=conn)

    user["verified"] = True
    return session_token, {"ok": True, "user": user, "method": clean_provider}


def login(*, email: str, password: str) -> tuple[str, dict]:
    normalized_email = _normalize_email(email)
    if not password:
        raise PlatformAuthError("Password is required.")

    check_rate_limit(f"login:{normalized_email}")

    with _connect() as conn:
        row = conn.execute(
            """
            SELECT a.*, c.password_hash, c.password_salt
            FROM platform_accounts a
            LEFT JOIN platform_credentials c ON c.account_id = a.id
            WHERE a.email = ?
            """,
            (normalized_email,),
        ).fetchone()
        if not row or not row["password_hash"]:
            raise PlatformAuthError("Invalid email or password.", status_code=401)
        if not _verify_password(password, row["password_hash"], row["password_salt"]):
            raise PlatformAuthError("Invalid email or password.", status_code=401)
        if not row["email_verified_at"]:
            raise PlatformAuthError(
                "Your account is not active yet. Verify your email before signing in.",
                status_code=403,
            )

        session_token = _issue_session(conn, account_id=row["id"])
        conn.commit()
        user = _user_payload(row, conn=conn)

    user["verified"] = True
    reset_rate_limit(f"login:{normalized_email}")
    return session_token, {"ok": True, "user": user}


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
            FROM platform_sessions s
            JOIN platform_accounts a ON a.id = s.account_id
            WHERE s.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row:
            return None
        if datetime.fromisoformat(row["expires_at"]) < now:
            conn.execute("DELETE FROM platform_sessions WHERE token_hash = ?", (token_hash,))
            conn.commit()
            return None

        user = _user_payload(row, conn=conn)

    user["verified"] = bool(row["email_verified_at"])
    return user


def logout(token: str | None) -> dict:
    clean = (token or "").strip()
    if clean:
        with _connect() as conn:
            conn.execute(
                "DELETE FROM platform_sessions WHERE token_hash = ?",
                (_hash_token(clean),),
            )
            conn.commit()
    return {"ok": True}


def verify_email(token: str) -> dict:
    clean = (token or "").strip()
    if not clean:
        raise PlatformAuthError("Verification token is required.")

    now = _utcnow()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT t.id AS token_id, t.used_at, t.expires_at, a.*
            FROM platform_auth_tokens t
            JOIN platform_accounts a ON a.id = t.account_id
            WHERE t.token_hash = ? AND t.purpose = 'verify_email'
            """,
            (_hash_token(clean),),
        ).fetchone()
        if not row:
            raise PlatformAuthError("Invalid or expired verification link.", status_code=400)
        if row["used_at"]:
            raise PlatformAuthError("This verification link has already been used.", status_code=400)
        if datetime.fromisoformat(row["expires_at"]) < now:
            raise PlatformAuthError("This verification link has expired.", status_code=400)

        verified_at = _iso(now)
        conn.execute(
            "UPDATE platform_accounts SET email_verified_at = ?, updated_at = ? WHERE id = ?",
            (verified_at, verified_at, row["id"]),
        )
        conn.execute(
            "UPDATE platform_auth_tokens SET used_at = ? WHERE id = ?",
            (verified_at, row["token_id"]),
        )
        conn.commit()

    return {
        "ok": True,
        "message": "Email verified. You can now sign in.",
        "email": row["email"],
    }


def request_password_reset(*, email: str) -> dict:
    normalized_email = _normalize_email(email)
    check_rate_limit(f"forgot:{normalized_email}")

    with _connect() as conn:
        row = conn.execute(
            "SELECT id, email FROM platform_accounts WHERE email = ?",
            (normalized_email,),
        ).fetchone()
        if not row:
            return {
                "ok": True,
                "message": "If an account exists for that email, a reset link has been sent.",
            }

        token = _store_auth_token(
            conn,
            account_id=row["id"],
            purpose="password_reset",
            ttl=PASSWORD_RESET_TTL,
        )
        conn.commit()

    action_url = platform_password_reset_email_url(token)

    send_auth_email(
        to=normalized_email,
        subject="Reset your OpenRx password",
        body_text="Use the link below to reset your OpenRx password.",
        action_url=action_url,
    )

    payload = {
        "ok": True,
        "message": "If an account exists for that email, a reset link has been sent.",
    }
    if _DEV_MODE:
        payload["dev_reset_url"] = action_url
    return payload


def reset_password(*, token: str, password: str) -> dict:
    clean = (token or "").strip()
    _validate_password(password)
    if not clean:
        raise PlatformAuthError("Reset token is required.")

    password_hash, password_salt = _hash_password(password)
    now = _utcnow()

    with _connect() as conn:
        row = conn.execute(
            """
            SELECT t.id AS token_id, t.used_at, t.expires_at, t.account_id
            FROM platform_auth_tokens t
            WHERE t.token_hash = ? AND t.purpose = 'password_reset'
            """,
            (_hash_token(clean),),
        ).fetchone()
        if not row:
            raise PlatformAuthError("Invalid or expired reset link.", status_code=400)
        if row["used_at"]:
            raise PlatformAuthError("This reset link has already been used.", status_code=400)
        if datetime.fromisoformat(row["expires_at"]) < now:
            raise PlatformAuthError("This reset link has expired.", status_code=400)

        account_id = row["account_id"]
        existing_cred = conn.execute(
            "SELECT account_id FROM platform_credentials WHERE account_id = ?",
            (account_id,),
        ).fetchone()
        if existing_cred:
            conn.execute(
                """
                UPDATE platform_credentials
                SET password_hash = ?, password_salt = ?
                WHERE account_id = ?
                """,
                (password_hash, password_salt, account_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO platform_credentials (account_id, password_hash, password_salt)
                VALUES (?, ?, ?)
                """,
                (account_id, password_hash, password_salt),
            )

        verified_at = _iso(now)
        conn.execute(
            "UPDATE platform_accounts SET updated_at = ? WHERE id = ?",
            (verified_at, account_id),
        )
        conn.execute(
            "UPDATE platform_auth_tokens SET used_at = ? WHERE id = ?",
            (verified_at, row["token_id"]),
        )
        _revoke_account_sessions(conn, account_id)
        conn.commit()

    return {"ok": True, "message": "Password updated. You can now sign in."}


def create_verified_account(
    *,
    email: str,
    password: str,
    display_name: str | None = None,
    send_verification: bool = False,
) -> dict:
    """Create a password account. Used by dev seed and future invite/bootstrap flows."""
    normalized_email = _normalize_email(email)
    _validate_password(password)
    password_hash, password_salt = _hash_password(password)
    now_dt = _utcnow()
    now = _iso(now_dt)
    verified_at = None if send_verification else now

    with _connect() as conn:
        existing = conn.execute(
            "SELECT id FROM platform_accounts WHERE email = ?",
            (normalized_email,),
        ).fetchone()
        if existing:
            raise PlatformAuthError("An account with this email already exists.", status_code=409)

        cursor = conn.execute(
            """
            INSERT INTO platform_accounts (
                email, display_name, email_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (normalized_email, display_name, verified_at, now, now),
        )
        account_id = cursor.lastrowid
        conn.execute(
            """
            INSERT INTO platform_credentials (account_id, password_hash, password_salt)
            VALUES (?, ?, ?)
            """,
            (account_id, password_hash, password_salt),
        )

        dev_reset_url = None
        if send_verification:
            token = _store_auth_token(
                conn,
                account_id=account_id,
                purpose="verify_email",
                ttl=EMAIL_VERIFY_TTL,
            )
            action_url = platform_verification_email_url(token)
            send_auth_email(
                to=normalized_email,
                subject="Verify your OpenRx email",
                body_text="Use the link below to verify your OpenRx account.",
                action_url=action_url,
            )
            if _DEV_MODE:
                dev_reset_url = action_url

        conn.commit()

    payload = {"ok": True, "email": normalized_email, "verified": not send_verification}
    if dev_reset_url:
        payload["dev_verify_url"] = dev_reset_url
    return payload
