"""Backward-compatible navigation helpers — prefer guideline_registry directly."""

from __future__ import annotations

from backend.services.evidence.guideline_registry import (
    AGS_BEERS_ORIGINAL_PUBLICATION_URL,
    GUIDELINE_REGISTRY,
    default_original_publication_url,
    guideline_navigation_url,
    guideline_registry_entry,
    infer_source_id,
)

AGS_BEERS_CRITERIA_URL = GUIDELINE_REGISTRY["ags_beers_2023"]["navigationUrl"]


def lookup_guideline_url(*, label: str = "", organization: str = "") -> str | None:
    return guideline_navigation_url(title=label, organization=organization)


def resolve_guideline_reference_url(
    url: str | None,
    *,
    label: str = "",
    organization: str = "",
) -> str | None:
    """Resolve a navigation URL for display only — never persist on evidence records."""
    navigation = guideline_navigation_url(title=label, organization=organization)
    if navigation:
        return navigation
    return url


def default_original_source_url(
    *,
    label: str = "",
    organization: str = "",
    canonical_url: str | None = None,
    original_url: str | None = None,
) -> str | None:
    if original_url:
        return original_url
    return default_original_publication_url(
        source_id=infer_source_id(title=label, organization=organization),
        title=label,
        organization=organization,
    )
