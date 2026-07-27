"""Integration tests for merged snap_2026_07_clinical_v1 governed knowledge snapshot."""

import pytest

from backend.api import build_frontend_summary
from backend.services.findings.clinical_bundle import build_clinical_analysis_bundle
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    active_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.reports.finding_catalog import build_findings_catalog_from_findings

MERGED_SNAPSHOT_ID = "snap_2026_07_clinical_v1"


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
    assert len(snapshot.criteria) == 82
    assert len(snapshot.evidence) == 82
    criterion_ids = {item["id"] for item in snapshot.criteria}
    assert "crit_metformin_egfr30" in criterion_ids
    assert "crit_warfarin_nsaid_bleeding" in criterion_ids
    assert "crit_guideline_hyperkalemia_raas_triple" in criterion_ids


def test_merged_snapshot_fires_warfarin_nsaid_interaction(merged_clinical_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={},
        medications=[
            {"generic_name": "warfarin", "rxcui": "11289"},
            {"generic_name": "ibuprofen", "rxcui": "5640"},
        ],
        snapshot=merged_clinical_snapshot_active,
    )
    warfarin_nsaid = [
        item for item in findings if item.finding_id == "crit_warfarin_nsaid_bleeding"
    ]
    assert len(warfarin_nsaid) == 1
    assert warfarin_nsaid[0].severity in {"high", "moderate"}


def test_merged_snapshot_fires_metformin_renal_contraindication(merged_clinical_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 24}, "conditions": ["type 2 diabetes"]},
        medications=[{"generic_name": "metformin", "rxcui": "6809"}],
        snapshot=merged_clinical_snapshot_active,
    )
    renal = [item for item in findings if item.finding_id == "crit_metformin_egfr30"]
    assert len(renal) == 1


def test_merged_snapshot_produces_clinical_findings_bundle(merged_clinical_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={},
        medications=[
            {"generic_name": "warfarin", "rxcui": "11289"},
            {"generic_name": "ibuprofen", "rxcui": "5640"},
        ],
        snapshot=merged_clinical_snapshot_active,
    )
    catalog = build_findings_catalog_from_findings(findings)
    result = {
        "patient": {"name": "Test", "age": 72, "conditions": [], "labs": {}},
        "medications": [],
        "executive_summary": {},
        "recommendation_registry": {"recommendations": []},
        "clinical_payload": {},
        "findings_catalog": catalog,
    }
    bundle = build_clinical_analysis_bundle(result)
    summary = build_frontend_summary(result)
    assert len(bundle["clinical_findings"]) == 1
    assert bundle["clinical_findings"][0]["recommendation"]["clinicianPrompt"]
    assert summary["clinical_findings"][0]["id"] == "crit_warfarin_nsaid_bleeding"


def test_merged_snapshot_fires_deprescribing_beers_benzodiazepine(merged_clinical_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"age": 72},
        medications=[
            {"status": "found", "generic_name": "lorazepam", "related_concepts": ["Benzodiazepine"]},
        ],
        snapshot=merged_clinical_snapshot_active,
    )
    matches = [
        item for item in findings if item.finding_id == "crit_deprescribing_beers_benzodiazepine_elderly"
    ]
    assert len(matches) == 1
    assert matches[0].severity in {"high", "moderate"}


def test_merged_snapshot_fires_lactation_lithium(merged_clinical_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"breastfeeding": True},
        medications=[{"status": "found", "generic_name": "lithium carbonate", "rxcui": "6448"}],
        snapshot=merged_clinical_snapshot_active,
    )
    matches = [item for item in findings if item.finding_id == "crit_lactation_lithium_lactation"]
    assert len(matches) == 1
    assert matches[0].severity in {"high", "moderate"}


def test_merged_snapshot_fires_lactation_ace_inhibitor_rxclass(merged_clinical_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"breastfeeding": True},
        medications=[
            {
                "status": "found",
                "generic_name": "lisinopril",
                "related_concepts": ["ACE Inhibitor"],
            },
        ],
        snapshot=merged_clinical_snapshot_active,
    )
    matches = [item for item in findings if item.finding_id == "crit_lactation_ace_inhibitor_lactation"]
    assert len(matches) == 1


def test_merged_snapshot_fires_geriatric_long_acting_benzodiazepine(merged_clinical_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"age": 72},
        medications=[{"status": "found", "generic_name": "diazepam", "rxcui": "3322"}],
        snapshot=merged_clinical_snapshot_active,
    )
    matches = [
        item
        for item in findings
        if item.finding_id == "crit_geriatric_geriatric_beers_long_acting_benzodiazepine"
    ]
    assert len(matches) == 1


def test_merged_snapshot_fires_guideline_af_anticoagulant_nsaid(merged_clinical_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"conditions": ["Atrial fibrillation"], "age": 72},
        medications=[
            {
                "status": "found",
                "generic_name": "warfarin",
                "related_concepts": ["Vitamin K Antagonist"],
            },
            {
                "status": "found",
                "generic_name": "ibuprofen",
                "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
            },
        ],
        snapshot=merged_clinical_snapshot_active,
    )
    matches = [
        item for item in findings if item.finding_id == "crit_guideline_af_anticoagulant_nsaid"
    ]
    assert len(matches) == 1
    assert matches[0].severity == "moderate"


def test_env_override_activates_snapshot_without_active_json(monkeypatch):
    deactivate_knowledge_snapshot()
    active_knowledge_snapshot.cache_clear()
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", MERGED_SNAPSHOT_ID)
    try:
        snapshot = active_knowledge_snapshot()
        assert snapshot is not None
        assert snapshot.snapshot_id == MERGED_SNAPSHOT_ID
        findings = evaluate_governed_criteria(
            patient={"labs": {"egfr": 24}},
            medications=[{"generic_name": "metformin", "rxcui": "6809"}],
        )
        assert any(item.finding_id == "crit_metformin_egfr30" for item in findings)
    finally:
        monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
        active_knowledge_snapshot.cache_clear()
