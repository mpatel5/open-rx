"""Tests for verified publisher originalSourceUrl overrides."""

from __future__ import annotations

from backend.services.evidence import knowledge_source_registry as ksr


def test_verified_publication_urls_applied_to_registry():
    registry = ksr.build_knowledge_source_registry()
    for source_id, expected_url in ksr.VERIFIED_PUBLICATION_URLS.items():
        source = registry[source_id]
        assert source.originalSourceUrl == expected_url
