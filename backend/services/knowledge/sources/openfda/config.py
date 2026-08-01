"""openFDA governed source configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass

from backend.paths import PROJECT_ROOT

OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"
OPENFDA_EVENT_URL = "https://api.fda.gov/drug/event.json"
DEFAULT_SYNC_ROOT = PROJECT_ROOT / "data" / "knowledge_sources" / "openfda"
OPENFDA_API_KEY_ENV = "OPENRX_OPENFDA_API_KEY"


@dataclass(frozen=True)
class OpenFdaConfig:
    api_key: str | None
    label_url: str = OPENFDA_LABEL_URL
    event_url: str = OPENFDA_EVENT_URL
    sync_root: str = str(DEFAULT_SYNC_ROOT)
    page_size: int = 100
    timeout_seconds: float = 30.0


def openfda_config_from_env() -> OpenFdaConfig:
    return OpenFdaConfig(
        api_key=os.environ.get(OPENFDA_API_KEY_ENV, "").strip() or None,
        sync_root=os.environ.get("OPENRX_OPENFDA_SYNC_ROOT", str(DEFAULT_SYNC_ROOT)),
    )
