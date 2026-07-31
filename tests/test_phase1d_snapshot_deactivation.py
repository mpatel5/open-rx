"""Phase 1D — DDI snapshot deactivation removes governed findings."""

from __future__ import annotations

import pytest

from backend.services.knowledge.dailymed_ddi_snapshot_pipeline import build_dailymed_ddi_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    active_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from tests.phase1d_ddi_fixtures import (
    SNAPSHOT_ID,
    fixture_object_document_fetcher,
    fixture_search_result,
    fixture_subject_document_fetcher,
    nsaid_object_codes,
    object_interactant_tokens,
    subject_interactant_tokens,
    warfarin_subject_codes,
)

MEDICATIONS = [
    {"generic_name": "warfarin", "rxcui": "11289"},
    {"generic_name": "ibuprofen", "rxcui": "5640"},
]


@pytest.fixture
def ddi_snapshot_root(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )
    return tmp_path


def test_deactivated_ddi_snapshot_produces_no_governed_findings(ddi_snapshot_root):
    build_dailymed_ddi_snapshot(
        subject_ingredient="warfarin",
        subject_codes=warfarin_subject_codes(),
        object_ingredient="ibuprofen",
        object_codes=nsaid_object_codes(),
        subject_interactant_tokens=subject_interactant_tokens(),
        object_interactant_tokens=object_interactant_tokens(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D deactivation test snapshot",
        validation_record_id="val_phase1d_deactivation",
        subject_search_fn=fixture_search_result,
        subject_document_fetcher=fixture_subject_document_fetcher,
        object_search_fn=fixture_search_result,
        object_document_fetcher=fixture_object_document_fetcher,
        mark_active=True,
    )

    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    active = evaluate_governed_criteria(
        patient={},
        medications=MEDICATIONS,
        snapshot=snapshot,
    )
    assert len([item for item in active if item.category == "drug_interaction"]) == 1

    deactivate_knowledge_snapshot()
    assert active_knowledge_snapshot() is None
    assert evaluate_governed_criteria(patient={}, medications=MEDICATIONS, snapshot=None) == []


def test_transitional_snapshot_does_not_backfill_source_extracted_ddi(
    ddi_snapshot_root,
    monkeypatch,
):
    build_dailymed_ddi_snapshot(
        subject_ingredient="warfarin",
        subject_codes=warfarin_subject_codes(),
        object_ingredient="ibuprofen",
        object_codes=nsaid_object_codes(),
        subject_interactant_tokens=subject_interactant_tokens(),
        object_interactant_tokens=object_interactant_tokens(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D deactivation isolation",
        validation_record_id="val_phase1d_deactivation_isolation",
        subject_search_fn=fixture_search_result,
        subject_document_fetcher=fixture_subject_document_fetcher,
        object_search_fn=fixture_search_result,
        object_document_fetcher=fixture_object_document_fetcher,
        mark_active=True,
    )
    activate_knowledge_snapshot(SNAPSHOT_ID)
    deactivate_knowledge_snapshot()

    transitional = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    try:
        if transitional is None:
            pytest.skip("Transitional snapshot not available in this workspace.")
        monkeypatch.setenv("OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY", "1")
        findings = evaluate_governed_criteria(
            patient={},
            medications=MEDICATIONS,
            snapshot=transitional,
        )
        assert findings == []
    finally:
        deactivate_knowledge_snapshot()
        monkeypatch.delenv("OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY", raising=False)
