"""Source-first cutover gate — production snapshot must not depend on legacy catalogs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.knowledge.dailymed_snapshot_pipeline import build_dailymed_source_snapshot
from backend.services.knowledge.provenance_policy import (
    PROVENANCE_LEGACY_MIGRATED,
    PROVENANCE_MANUAL_TEST,
    PROVENANCE_SOURCE_EXTRACTED,
    is_production_eligible_criterion,
)
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from tests.phase1c_dailymed_fixtures import (
    SNAPSHOT_ID,
    fixture_document_fetcher,
    fixture_search_result,
    fixture_subject_codes,
)


def test_transitional_snapshot_is_not_production_eligible():
    snapshot = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    assert snapshot is not None
    try:
        manifest = snapshot.manifest or {}
        assert manifest.get("production_eligible") is False
        assert manifest.get("snapshot_kind") == "transitional_migration"
        eligible = [item for item in snapshot.criteria if is_production_eligible_criterion(item)]
        assert eligible == []
        classifications = {item.get("provenanceClassification") for item in snapshot.criteria}
        assert PROVENANCE_SOURCE_EXTRACTED not in classifications
        assert PROVENANCE_LEGACY_MIGRATED in classifications or PROVENANCE_MANUAL_TEST in classifications
    finally:
        deactivate_knowledge_snapshot()


def test_dailymed_source_snapshot_builds_without_legacy_catalogs(tmp_path, monkeypatch):
    """Phase 1C gate: DailyMed SPL ingestion produces production-eligible criteria without catalogs."""
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    output = build_dailymed_source_snapshot(
        ingredient_name="metformin",
        subject_codes=fixture_subject_codes(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1C DailyMed-only production snapshot proof",
        validation_record_id="val_phase1c_cutover_gate",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
        output_root=tmp_path / "snapshots" / SNAPSHOT_ID,
        mark_active=True,
    )
    criteria = list((output / "criteria").glob("*.json"))
    assert criteria
    for path in criteria:
        payload = json.loads(path.read_text())
        assert payload["provenanceClassification"] == PROVENANCE_SOURCE_EXTRACTED
        assert is_production_eligible_criterion(payload)


@pytest.mark.xfail(
    reason="MedlinePlus and multi-source guideline ingestion not yet implemented",
    strict=True,
)
def test_production_snapshot_builds_without_legacy_catalogs():
    """
    Final cutover gate:

    Rebuild the active clinical knowledge snapshot using only DailyMed, approved
    clinical guideline, and MedlinePlus source documents. Do not read any legacy
    clinical JSON catalog. Findings must come entirely from source_extracted criteria.
    """
    raise NotImplementedError(
        "Extend with guideline and MedlinePlus source ingestion before enabling full cutover."
    )
