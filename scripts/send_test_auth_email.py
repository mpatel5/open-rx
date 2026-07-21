#!/usr/bin/env python3
"""Send a test clinician auth email using the configured Resend or SMTP settings."""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

load_dotenv(override=True)

from backend.services.identity.auth_email import send_auth_email, verification_email_url  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Send a test OpenRx auth email.")
    parser.add_argument("email", help="Recipient email address")
    args = parser.parse_args()

    if not os.environ.get("RESEND_API_KEY") and not os.environ.get("OPENRX_SMTP_HOST"):
        print(
            "No email provider configured.\n\n"
            "Recommended: add RESEND_API_KEY to .env (https://resend.com).\n"
            "On the free tier you can send to the email you signed up with using:\n"
            "  RESEND_FROM=OpenRx <onboarding@resend.dev>\n",
            file=sys.stderr,
        )
        return 1

    token = "test-token-preview"
    send_auth_email(
        to=args.email,
        subject="OpenRx test — verify your clinician account",
        body_text="This is a test verification email from OpenRx.",
        action_url=verification_email_url(token),
    )
    print(f"Test email sent to {args.email}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
