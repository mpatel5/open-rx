"""Phase 1C — snapshot deactivation must remove governed source-extracted findings."""

from __future__ import annotations

import pytest

from backend.services.knowledge.dailymed_snapshot_pipeline import build_dailymed_source_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    active_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from tests.phase1c_dailymed_fixtures import (
    SNAPSHOT_ID,
    fixture_document_fetcher,
    fixture_search_result,
    fixture_subject_codes,
)

PATIENT = {"labs": {"egfr": 24}}
MEDICATIONS = [{"generic_name": "metformin", "rxcui": "6809"}]


@pytest.fixture
def dailymed_snapshot_root(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )
    return tmp_path


def test_deactivated_snapshot_produces_no_governed_findings(dailymed_snapshot_root):
    build_dailymed_source_snapshot(
        ingredient_name="metformin",
        subject_codes=fixture_subject_codes(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1C deactivation test snapshot",
        validation_record_id="val_phase1c_deactivation",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
        mark_active=True,
    )

    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    active = evaluate_governed_criteria(
        patient=PATIENT,
        medications=MEDICATIONS,
        snapshot=snapshot,
    )
    renal = [item for item in active if item.category == "renal_contraindication"]
    assert len(renal) == 1

    deactivate_knowledge_snapshot()
    assert active_knowledge_snapshot() is None

    inactive = evaluate_governed_criteria(
        patient=PATIENT,
        medications=MEDICATIONS,
        snapshot=None,
    )
    assert inactive == []


def test_transitional_catalog_snapshot_does_not_recreate_source_extracted_finding(
    dailymed_snapshot_root,
    monkeypatch,
):
    """With source_extracted_only mode, legacy/transitional snapshots must not backfill."""
    build_dailymed_source_snapshot(
        ingredient_name="metformin",
        subject_codes=fixture_subject_codes(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1C deactivation isolation",
        validation_record_id="val_phase1c_deactivation_isolation",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
        mark_active=True,
    )
    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    deactivate_knowledge_snapshot()

    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    transitional = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    try:
        if transitional is None:
            pytest.skip("Transitional snapshot not available in this workspace.")
        monkeypatch.setenv("OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY", "1")
        findings = evaluate_governed_criteria(
            patient=PATIENT,
            medications=MEDICATIONS,
            snapshot=transitional,
        )
        source_extracted = [
            item for item in findings
            if (item.extra or {}).get("knowledge_snapshot_id") == SNAPSHOT_ID
        ]
        assert source_extracted == []
        assert findings == []
    finally:
        deactivate_knowledge_snapshot()
        monkeypatch.delenv("OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY", raising=False)
