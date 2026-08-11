"""Load governed substance-related official source catalogs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.knowledge.sources.substance_related_risk.validation import (
    CLINICAL_DOMAIN,
    assert_https_official_url,
)

DEFAULT_CATALOG_PATH = (
    PROJECT_ROOT
    / "data"
    / "knowledge_sources"
    / "manifests"
    / "substance_related_risk"
    / "source_catalog_v1.json"
)


def load_source_catalog(path: Path | None = None) -> dict[str, Any]:
    catalog_path = path or DEFAULT_CATALOG_PATH
    payload = json.loads(catalog_path.read_text(encoding="utf-8"))
    if str(payload.get("clinical_domain") or "") != CLINICAL_DOMAIN:
        raise ValueError("substance_source_catalog_invalid_domain")
    documents = list(payload.get("documents") or [])
    for entry in documents:
        publisher_key = str(entry.get("publisher_key") or "")
        official_url = str(entry.get("official_source_url") or "")
        if official_url:
            assert_https_official_url(official_url, publisher=publisher_key)
        if entry.get("registry_only"):
            continue
        if not str(entry.get("source_type") or ""):
            raise ValueError(f"substance_source_catalog_missing_source_type:{entry.get('source_id')}")
    payload["documents"] = documents
    return payload
