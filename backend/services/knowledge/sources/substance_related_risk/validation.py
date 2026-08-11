"""Validation helpers for governed substance-related official source intake."""

from __future__ import annotations

import re
from urllib.parse import urlparse

CLINICAL_DOMAIN = "substance_related_risk"

ALLOWED_PUBLISHER_DOMAINS = {
    "fda.gov": ("www.fda.gov",),
    "cdc.gov": ("www.cdc.gov",),
    "nida.nih.gov": ("nida.nih.gov", "www.nida.nih.gov", "datashare.nida.nih.gov"),
    "samhsa.gov": ("www.samhsa.gov", "store.samhsa.gov"),
    "sitecorecontenthub.cloud": ("scan-q-002.sitecorecontenthub.cloud",),
}

DISALLOWED_HOST_PATTERNS = (
    re.compile(r"\b(mirror|copy|archive\.org|scribd|slideshare)\b", re.I),
)


def normalize_host(url: str) -> str:
    return (urlparse(str(url or "").strip()).hostname or "").lower()


def assert_https_official_url(url: str, *, publisher: str) -> None:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme != "https":
        raise ValueError(f"substance_source_requires_https:{publisher}")
    host = normalize_host(url)
    if not host:
        raise ValueError(f"substance_source_missing_host:{publisher}")
    allowed = ALLOWED_PUBLISHER_DOMAINS.get(publisher)
    if allowed and host not in allowed:
        raise ValueError(f"substance_source_official_domain_mismatch:{publisher}:{host}")
    if any(pattern.search(host) for pattern in DISALLOWED_HOST_PATTERNS):
        raise ValueError(f"substance_source_disallowed_mirror:{host}")


def infer_media_type(*, content_type: str | None, url: str) -> str:
    lowered = str(content_type or "").split(";")[0].strip().lower()
    if lowered:
        return lowered
    path = urlparse(url).path.lower()
    if path.endswith(".pdf"):
        return "application/pdf"
    if path.endswith(".json"):
        return "application/json"
    return "text/html"


def registry_record_complete(record: dict) -> list[str]:
    errors: list[str] = []
    source_id = str(record.get("source_id") or "")
    if not source_id:
        errors.append("registry_missing_source_id")
    for field in (
        "source_type",
        "publisher",
        "title",
        "official_source_url",
        "document_identifier",
        "document_version",
        "retrieved_at",
        "content_hash",
        "media_type",
        "license_status",
        "review_status",
        "clinical_domain",
    ):
        if not str(record.get(field) or ""):
            errors.append(f"registry_missing_{field}:{source_id}")
    if str(record.get("clinical_domain") or "") != CLINICAL_DOMAIN:
        errors.append(f"registry_invalid_clinical_domain:{source_id}")
    if str(record.get("review_status") or "") != "needs_review":
        errors.append(f"registry_review_status_must_be_needs_review:{source_id}")
    if record.get("active") is True:
        errors.append(f"registry_must_remain_inactive:{source_id}")
    if not record.get("registry_only") and not str(record.get("local_artifact_path") or ""):
        errors.append(f"registry_missing_local_artifact_path:{source_id}")
    official_url = str(record.get("official_source_url") or "")
    if official_url and not official_url.startswith("https://"):
        errors.append(f"registry_requires_https:{source_id}")
    return errors
