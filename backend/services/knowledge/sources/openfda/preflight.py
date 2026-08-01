"""openFDA production synchronization preflight checks."""

from __future__ import annotations

import os
from typing import Any

from backend.services.knowledge.sources.openfda.config import OPENFDA_EVENT_URL, OPENFDA_LABEL_URL


class OpenFdaConfigurationError(RuntimeError):
    """Raised when production openFDA synchronization cannot proceed safely."""


def openfda_api_key_configured() -> bool:
    return bool(os.environ.get("OPENRX_OPENFDA_API_KEY", "").strip())


def preflight_openfda_production_sync(*, require_api_key: bool = True) -> dict[str, Any]:
    """
    Confirm production sync prerequisites without exposing secret values.

    Returns a redaction-safe status payload suitable for operator logs.
    """
    configured = openfda_api_key_configured()
    if require_api_key and not configured:
        raise OpenFdaConfigurationError(
            "OPENRX_OPENFDA_API_KEY is required for production openFDA synchronization"
        )
    return {
        "api_key_configured": configured,
        "label_endpoint": OPENFDA_LABEL_URL,
        "event_endpoint": OPENFDA_EVENT_URL,
        "https_required": True,
        "runtime_patient_query_forbidden": True,
    }
