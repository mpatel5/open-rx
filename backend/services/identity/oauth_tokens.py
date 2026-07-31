"""Verify Google and Apple identity tokens for patient OAuth sign-in."""

from __future__ import annotations

import os
from functools import lru_cache

import jwt
import requests
from jwt import PyJWKClient

GOOGLE_CLIENT_ID = os.environ.get("OPENRX_GOOGLE_CLIENT_ID", "").strip()
APPLE_CLIENT_ID = os.environ.get("OPENRX_APPLE_CLIENT_ID", "").strip()
MICROSOFT_CLIENT_ID = os.environ.get("OPENRX_MICROSOFT_CLIENT_ID", "").strip()
_APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"
_GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
_MICROSOFT_JWKS_URL = "https://login.microsoftonline.com/common/discovery/v2.0/keys"


class OAuthVerificationError(Exception):
    def __init__(self, message: str, *, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


@lru_cache(maxsize=1)
def _apple_jwks_client() -> PyJWKClient:
    return PyJWKClient(_APPLE_JWKS_URL)


@lru_cache(maxsize=1)
def _microsoft_jwks_client() -> PyJWKClient:
    return PyJWKClient(_MICROSOFT_JWKS_URL)


def verify_microsoft_id_token(id_token: str) -> dict:
    clean = (id_token or "").strip()
    if not clean:
        raise OAuthVerificationError("Microsoft sign-in token is required.")
    if not MICROSOFT_CLIENT_ID:
        raise OAuthVerificationError(
            "Microsoft sign-in is not configured on this server.",
            status_code=503,
        )

    try:
        signing_key = _microsoft_jwks_client().get_signing_key_from_jwt(clean)
        payload = jwt.decode(
            clean,
            signing_key.key,
            algorithms=["RS256"],
            audience=MICROSOFT_CLIENT_ID,
            options={"verify_iss": False},
        )
    except jwt.PyJWTError as exc:
        raise OAuthVerificationError("Microsoft sign-in could not be verified.", status_code=401) from exc

    issuer = (payload.get("iss") or "").strip()
    if not issuer.startswith("https://login.microsoftonline.com/"):
        raise OAuthVerificationError("Microsoft sign-in issuer mismatch.", status_code=401)

    email = (
        (payload.get("preferred_username") or payload.get("email") or "").strip().lower()
    )
    subject = (payload.get("oid") or payload.get("sub") or "").strip()
    if not email or not subject:
        raise OAuthVerificationError(
            "Microsoft sign-in did not include an email address.",
            status_code=401,
        )

    return {
        "email": email,
        "subject": subject,
        "name": (payload.get("name") or "").strip() or None,
    }


def verify_google_id_token(id_token: str) -> dict:
    clean = (id_token or "").strip()
    if not clean:
        raise OAuthVerificationError("Google sign-in token is required.")
    if not GOOGLE_CLIENT_ID:
        raise OAuthVerificationError("Google sign-in is not configured on this server.", status_code=503)

    try:
        response = requests.get(
            _GOOGLE_TOKENINFO_URL,
            params={"id_token": clean},
            timeout=10,
        )
    except requests.RequestException as exc:
        raise OAuthVerificationError("Could not verify Google sign-in. Try again.") from exc

    if response.status_code != 200:
        raise OAuthVerificationError("Google sign-in could not be verified.", status_code=401)

    payload = response.json()
    audience = payload.get("aud") or payload.get("azp")
    if audience != GOOGLE_CLIENT_ID:
        raise OAuthVerificationError("Google sign-in audience mismatch.", status_code=401)
    if payload.get("email_verified") not in (True, "true"):
        raise OAuthVerificationError("Google account email is not verified.", status_code=401)

    email = (payload.get("email") or "").strip().lower()
    subject = (payload.get("sub") or "").strip()
    if not email or not subject:
        raise OAuthVerificationError("Google sign-in did not include an email address.", status_code=401)

    return {
        "email": email,
        "subject": subject,
        "name": (payload.get("name") or "").strip() or None,
    }


def verify_apple_id_token(id_token: str) -> dict:
    clean = (id_token or "").strip()
    if not clean:
        raise OAuthVerificationError("Apple sign-in token is required.")
    if not APPLE_CLIENT_ID:
        raise OAuthVerificationError("Apple sign-in is not configured on this server.", status_code=503)

    try:
        signing_key = _apple_jwks_client().get_signing_key_from_jwt(clean)
        payload = jwt.decode(
            clean,
            signing_key.key,
            algorithms=["RS256"],
            audience=APPLE_CLIENT_ID,
            issuer="https://appleid.apple.com",
        )
    except jwt.PyJWTError as exc:
        raise OAuthVerificationError("Apple sign-in could not be verified.", status_code=401) from exc

    email = (payload.get("email") or "").strip().lower()
    subject = (payload.get("sub") or "").strip()
    if not subject:
        raise OAuthVerificationError("Apple sign-in did not include a user id.", status_code=401)

    return {
        "email": email or f"{subject}@privaterelay.appleid.com",
        "subject": subject,
        "name": None,
    }
