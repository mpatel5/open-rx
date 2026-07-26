"""Transactional email for clinician account verification and password reset."""

from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage

import requests

logger = logging.getLogger("openrx.auth_email")

# When you're ready for real email delivery, set OPENRX_AUTH_DEV_MODE=0 and configure Resend or SMTP.
DEV_MODE = os.environ.get("OPENRX_AUTH_DEV_MODE", "1") == "1"
APP_BASE_URL = os.environ.get("OPENRX_APP_BASE_URL", "http://localhost:5173").rstrip("/")
RESEND_API_URL = "https://api.resend.com/emails"


def _smtp_configured() -> bool:
    return bool(os.environ.get("OPENRX_SMTP_HOST"))


def _resend_configured() -> bool:
    return bool(os.environ.get("RESEND_API_KEY"))


def _format_message(body_text: str, action_url: str) -> str:
    return (
        f"{body_text.strip()}\n\n"
        f"{action_url}\n\n"
        "If you did not request this, you can ignore this email."
    )


def _send_via_resend(*, to: str, subject: str, message: str) -> None:
    response = requests.post(
        RESEND_API_URL,
        headers={
            "Authorization": f"Bearer {os.environ['RESEND_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={
            "from": os.environ.get("RESEND_FROM", "OpenRx <onboarding@resend.dev>"),
            "to": [to],
            "subject": subject,
            "text": message,
        },
        timeout=15,
    )
    if response.status_code >= 400:
        detail = response.text.strip() or response.reason
        raise RuntimeError(f"Resend API error ({response.status_code}): {detail}")


def _send_via_smtp(*, to: str, subject: str, message: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ.get("OPENRX_SMTP_FROM", "noreply@openrx.local")
    msg["To"] = to
    msg.set_content(message)

    host = os.environ["OPENRX_SMTP_HOST"]
    port = int(os.environ.get("OPENRX_SMTP_PORT", "587"))
    user = os.environ.get("OPENRX_SMTP_USER")
    password = os.environ.get("OPENRX_SMTP_PASSWORD")

    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.starttls()
        if user and password:
            smtp.login(user, password)
        smtp.send_message(msg)


def send_auth_email(*, to: str, subject: str, body_text: str, action_url: str) -> None:
    """Send a plain-text auth email via Resend, SMTP, or dev logging."""
    message = _format_message(body_text, action_url)

    if _resend_configured():
        _send_via_resend(to=to, subject=subject, message=message)
        logger.info("Auth email sent via Resend to %s — %s", to, subject)
        return

    if DEV_MODE or not _smtp_configured():
        logger.info("Auth email to %s — %s\n%s", to, subject, action_url)
        return

    _send_via_smtp(to=to, subject=subject, message=message)
    logger.info("Auth email sent via SMTP to %s — %s", to, subject)


def verification_email_url(token: str) -> str:
    return f"{APP_BASE_URL}/?auth=verify&token={token}"


def password_reset_email_url(token: str) -> str:
    return f"{APP_BASE_URL}/?auth=reset&token={token}"


def platform_verification_email_url(token: str) -> str:
    return f"{APP_BASE_URL}/sign-in/verify-email?token={token}"


def platform_password_reset_email_url(token: str) -> str:
    return f"{APP_BASE_URL}/sign-in/reset-password?token={token}"