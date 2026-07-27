"""Integration tests for archived snap_2026_07_clinical_v1 transitional snapshot."""

import pytest

from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    active_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)

MERGED_SNAPSHOT_ID = "snap_2026_07_clinical_v1"
PRODUCTION_SNAPSHOT_ID = "snap_2026_08_guideline_combined_v1"


@pytest.fixture
def merged_clinical_snapshot_active():
    from backend.services.knowledge.snapshot import _load_snapshot

    snapshot = _load_snapshot(MERGED_SNAPSHOT_ID)
    if snapshot is None:
        pytest.skip("Transitional clinical snapshot not available.")
    yield snapshot


def test_merged_snapshot_loads_all_criteria(merged_clinical_snapshot_active):
    snapshot = merged_clinical_snapshot_active
    assert snapshot.snapshot_id == MERGED_SNAPSHOT_ID
    assert snapshot.manifest.get("production_eligible") is False
    assert snapshot.manifest.get("snapshot_kind") == "transitional_migration"
    assert snapshot.manifest.get("active") is False
    assert len(snapshot.criteria) == 82
    assert len(snapshot.evidence) == 82
    criterion_ids = {item["id"] for item in snapshot.criteria}
    assert "crit_metformin_egfr30" in criterion_ids
    assert "crit_warfarin_nsaid_bleeding" in criterion_ids
    assert "crit_guideline_hyperkalemia_raas_triple" in criterion_ids


def test_transitional_snapshot_legacy_criteria_do_not_fire(merged_clinical_snapshot_active):
    """Zero-legacy mode must not emit catalog-imported transitional criteria."""
    scenarios = [
        (
            {},
            [
                {"generic_name": "warfarin", "rxcui": "11289"},
                {"generic_name": "ibuprofen", "rxcui": "5640"},
            ],
            "crit_warfarin_nsaid_bleeding",
        ),
        (
            {"labs": {"egfr": 24}, "conditions": ["type 2 diabetes"]},
            [{"generic_name": "metformin", "rxcui": "6809"}],
            "crit_metformin_egfr30",
        ),
        (
            {"age": 72},
            [{"status": "found", "generic_name": "lorazepam", "related_concepts": ["Benzodiazepine"]}],
            "crit_deprescribing_beers_benzodiazepine_elderly",
        ),
    ]
    for patient, medications, legacy_id in scenarios:
        findings = evaluate_governed_criteria(
            patient=patient,
            medications=medications,
            snapshot=merged_clinical_snapshot_active,
        )
        assert not any(item.finding_id == legacy_id for item in findings), legacy_id


def test_env_override_activates_production_snapshot_without_active_json(monkeypatch):
    deactivate_knowledge_snapshot()
    active_knowledge_snapshot.cache_clear()
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", PRODUCTION_SNAPSHOT_ID)
    try:
        snapshot = active_knowledge_snapshot()
        assert snapshot is not None
        assert snapshot.snapshot_id == PRODUCTION_SNAPSHOT_ID
        assert snapshot.manifest.get("production_eligible") is True
    finally:
        monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
        active_knowledge_snapshot.cache_clear()
