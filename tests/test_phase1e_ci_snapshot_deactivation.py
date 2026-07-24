"""Phase 1E — CI snapshot deactivation removes governed findings."""

from __future__ import annotations

import pytest

from backend.services.knowledge.dailymed_ci_snapshot_pipeline import build_dailymed_ci_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    active_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from tests.phase1e_ci_fixtures import (
    SNAPSHOT_ID,
    ace_inhibitor_subject_codes,
    fixture_document_fetcher,
    fixture_search_result,
    pregnancy_applicability,
    pregnancy_condition_tokens,
)

PATIENT = {"pregnant": True, "age": 28}
MEDICATIONS = [{"generic_name": "lisinopril", "rxcui": "29046"}]


@pytest.fixture
def ci_snapshot_root(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )
    return tmp_path


def test_deactivated_ci_snapshot_produces_no_governed_findings(ci_snapshot_root):
    build_dailymed_ci_snapshot(
        ingredient_name="lisinopril",
        subject_codes=ace_inhibitor_subject_codes(),
        condition_id="pregnancy",
        condition_match_tokens=pregnancy_condition_tokens(),
        applicability=pregnancy_applicability(),
        trigger_id="pregnancy",
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1E deactivation test snapshot",
        validation_record_id="val_phase1e_deactivation",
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
    assert len([item for item in active if item.category == "contraindication"]) == 1

    deactivate_knowledge_snapshot()
    assert active_knowledge_snapshot() is None
    assert evaluate_governed_criteria(
        patient=PATIENT,
        medications=MEDICATIONS,
        snapshot=None,
    ) == []


def test_transitional_snapshot_does_not_backfill_source_extracted_ci(
    ci_snapshot_root,
    monkeypatch,
):
    build_dailymed_ci_snapshot(
        ingredient_name="lisinopril",
        subject_codes=ace_inhibitor_subject_codes(),
        condition_id="pregnancy",
        condition_match_tokens=pregnancy_condition_tokens(),
        applicability=pregnancy_applicability(),
        trigger_id="pregnancy",
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1E deactivation isolation",
        validation_record_id="val_phase1e_deactivation_isolation",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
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
            patient=PATIENT,
            medications=MEDICATIONS,
            snapshot=transitional,
        )
        assert findings == []
    finally:
        deactivate_knowledge_snapshot()
        monkeypatch.delenv("OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY", raising=False)
