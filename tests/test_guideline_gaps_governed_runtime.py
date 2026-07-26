"""Phase 3.1c-2 — Family #12 governed AF runtime with catalog fallback."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from backend.services.clinical.guideline_gaps_production import build_guideline_gaps_production
from backend.services.intelligence.families.guideline_gaps import evaluate_guideline_gaps_findings
from backend.services.knowledge.guideline_gaps_governed_runtime import (
    GOVERNED_AF_ENV,
    GOVERNED_HYPERKALEMIA_SHADOW_ENV,
    governed_af_runtime_available,
    governed_hyperkalemia_runtime_available,
)
from backend.services.knowledge.guideline_parity import AF_ANTICOAGULATION_GAP_RULE_ID
from backend.services.knowledge.snapshot import active_knowledge_snapshot
from tests.phase1d_guideline_fixtures import SNAPSHOT_ID, af_patient

_REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
_PRODUCTION_MODULE = _REPO_ROOT / "backend/services/clinical/guideline_gaps_production.py"
_EXTRACTION_MODULE = _REPO_ROOT / "backend/services/knowledge/guideline_candidate_pipeline.py"
_HYPERKALEMIA_SNAPSHOT_ID = "snap_2026_07_guideline_v1"


@pytest.fixture
def af_governed_env(monkeypatch):
    monkeypatch.setenv(GOVERNED_AF_ENV, "1")
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", SNAPSHOT_ID)
    from backend.services.knowledge.snapshot import active_knowledge_snapshot

    active_knowledge_snapshot.cache_clear()
    yield
    monkeypatch.delenv(GOVERNED_AF_ENV, raising=False)
    monkeypatch.delenv("OPENRX_GOVERNED_PARALLEL", raising=False)
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    active_knowledge_snapshot.cache_clear()


def test_governed_af_runtime_available_with_af_snapshot(monkeypatch):
    from backend.services.knowledge.snapshot import active_knowledge_snapshot

    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", SNAPSHOT_ID)
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    active_knowledge_snapshot.cache_clear()
    assert governed_af_runtime_available() is True
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    active_knowledge_snapshot.cache_clear()
    assert governed_af_runtime_available() is False


def test_catalog_only_when_governed_runtime_disabled(monkeypatch):
    monkeypatch.delenv(GOVERNED_AF_ENV, raising=False)
    patient, risk_calculators = af_patient(sex="male", score=2)
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": [], "routing_mode": "condition_routed"},
    ):
        result = build_guideline_gaps_production(
            medications=[{"generic_name": "metoprolol"}],
            patient=patient,
            risk_calculators=risk_calculators,
        )
    assert result.governed_runtime.get("enabled") is not True
    rule_ids = {item.get("rule_id") for item in result.findings}
    assert AF_ANTICOAGULATION_GAP_RULE_ID in rule_ids or not rule_ids


def test_governed_af_replaces_catalog_slice_when_enabled(af_governed_env):
    patient, risk_calculators = af_patient(sex="male", score=2)
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": [], "routing_mode": "condition_routed"},
    ):
        result = build_guideline_gaps_production(
            medications=[{"generic_name": "metoprolol"}],
            patient=patient,
            risk_calculators=risk_calculators,
        )
    assert result.governed_runtime.get("enabled") is True
    assert result.governed_runtime.get("authoritative_path") == "governed_criteria"
    af_entries = [item for item in result.findings if item.get("rule_id") == AF_ANTICOAGULATION_GAP_RULE_ID]
    assert len(af_entries) == 1
    assert af_entries[0].get("match_type") == "governed_guideline_criterion"
    assert result.governed_runtime.get("shadow_parity", {}).get("parity") is True


def test_non_af_rules_still_use_catalog_evaluator(af_governed_env):
    from backend.services.evidence.condition_router import resolve_active_routes

    patient = {
        "age": 71,
        "conditions": ["Chronic obstructive pulmonary disease (COPD)"],
    }
    routes = resolve_active_routes(patient["conditions"], patient)
    medications = [
        {
            "status": "found",
            "generic_name": "tiotropium",
            "related_concepts": ["Long-Acting Muscarinic Antagonist"],
        },
    ]
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        result = build_guideline_gaps_production(medications=medications, patient=patient)
    copd_entries = [
        item for item in result.findings if item.get("rule_id") == "copd_bronchodilator_monotherapy_gap"
    ]
    if copd_entries:
        assert copd_entries[0].get("match_type") != "governed_guideline_criterion"


def test_ci_family_surfaces_governed_runtime_metadata(af_governed_env):
    patient, risk_calculators = af_patient(sex="male", score=2)
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": [], "routing_mode": "condition_routed"},
    ):
        findings, report = evaluate_guideline_gaps_findings(
            patient=patient,
            medications=[{"generic_name": "metoprolol"}],
            risk_calculators=risk_calculators,
        )
    assert report.get("governed_runtime", {}).get("enabled") is True
    assert report.get("governed_runtime", {}).get("shadow_parity")
    assert any(item.rule_id == AF_ANTICOAGULATION_GAP_RULE_ID for item in findings)


def test_extraction_pipeline_does_not_reference_family12_runtime():
    extraction = _EXTRACTION_MODULE.read_text()
    assert "guideline_gaps_production" not in extraction
    assert "guideline_gaps_governed_runtime" not in extraction


def test_production_does_not_reference_promotion_gate():
    production = _PRODUCTION_MODULE.read_text()
    assert "guideline_candidate_promotion" not in production
    assert "promote_reviewed_candidates_to_snapshot" not in production


@pytest.fixture
def hyperkalemia_shadow_env(monkeypatch):
    monkeypatch.setenv(GOVERNED_HYPERKALEMIA_SHADOW_ENV, "1")
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", _HYPERKALEMIA_SNAPSHOT_ID)
    from backend.services.knowledge.snapshot import active_knowledge_snapshot

    active_knowledge_snapshot.cache_clear()
    yield
    monkeypatch.delenv(GOVERNED_HYPERKALEMIA_SHADOW_ENV, raising=False)
    monkeypatch.delenv("OPENRX_GOVERNED_PARALLEL", raising=False)
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    active_knowledge_snapshot.cache_clear()


def test_governed_hyperkalemia_runtime_available_with_guideline_snapshot(monkeypatch):
    from backend.services.knowledge.snapshot import active_knowledge_snapshot

    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", _HYPERKALEMIA_SNAPSHOT_ID)
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    active_knowledge_snapshot.cache_clear()
    assert governed_hyperkalemia_runtime_available() is True
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    active_knowledge_snapshot.cache_clear()
    assert governed_hyperkalemia_runtime_available() is False


def test_hyperkalemia_governed_authoritative_when_flag_enabled(hyperkalemia_shadow_env):
    from backend.services.evidence.condition_router import resolve_active_routes

    patient = {
        "age": 72,
        "conditions": ["Hypertension", "Chronic kidney disease stage 3"],
        "labs": {"potassium": 5.2, "egfr": 48},
    }
    routes = resolve_active_routes(patient["conditions"], patient)
    medications = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        result = build_guideline_gaps_production(medications=medications, patient=patient)

    hyperkalemia_entries = [
        item for item in result.findings if item.get("rule_id") == "hyperkalemia_raas_triple"
    ]
    assert len(hyperkalemia_entries) == 1
    assert hyperkalemia_entries[0].get("match_type") == "governed_guideline_criterion"
    assert result.governed_runtime.get("enabled") is True
    assert result.governed_runtime.get("shadow_parity", {}).get("parity") is True


def test_hyperkalemia_flag_off_uses_catalog_fallback(monkeypatch):
    from backend.services.evidence.condition_router import resolve_active_routes
    from backend.services.knowledge.snapshot import active_knowledge_snapshot

    monkeypatch.delenv(GOVERNED_HYPERKALEMIA_SHADOW_ENV, raising=False)
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", _HYPERKALEMIA_SNAPSHOT_ID)
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    active_knowledge_snapshot.cache_clear()

    patient = {
        "age": 72,
        "conditions": ["Hypertension", "Chronic kidney disease stage 3"],
        "labs": {"potassium": 5.2, "egfr": 48},
    }
    routes = resolve_active_routes(patient["conditions"], patient)
    medications = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        result = build_guideline_gaps_production(medications=medications, patient=patient)

    shadow = result.governed_runtime.get("hyperkalemia_shadow") or {}
    assert shadow.get("enabled") is not True
    assert shadow.get("reason") == "governed_runtime_not_enabled"
    hyperkalemia_entries = [
        item for item in result.findings if item.get("rule_id") == "hyperkalemia_raas_triple"
    ]
    assert len(hyperkalemia_entries) == 1
    assert hyperkalemia_entries[0].get("match_type") != "governed_guideline_criterion"
    active_knowledge_snapshot.cache_clear()


def test_ci_family_surfaces_hyperkalemia_governed_metadata(hyperkalemia_shadow_env):
    from backend.services.evidence.condition_router import resolve_active_routes

    patient = {
        "age": 72,
        "conditions": ["Hypertension", "Chronic kidney disease stage 3"],
        "labs": {"potassium": 5.2, "egfr": 48},
    }
    routes = resolve_active_routes(patient["conditions"], patient)
    medications = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        findings, report = evaluate_guideline_gaps_findings(
            patient=patient,
            medications=medications,
        )
    assert report.get("governed_runtime", {}).get("shadow_parity", {}).get("parity") is True
    assert any(item.rule_id == "hyperkalemia_raas_triple" for item in findings)
    assert any(
        item.match_type == "governed_guideline_criterion"
        for item in findings
        if item.rule_id == "hyperkalemia_raas_triple"
    )


def test_hyperkalemia_governed_authoritative_replaces_catalog(hyperkalemia_shadow_env):
    """Registry marks hyperkalemia governed authoritative when runtime flag is enabled."""
    from backend.services.evidence.condition_router import resolve_active_routes
    from backend.services.knowledge.guideline_migration_registry import migration_rule_index

    registry = json.loads(
        (_REPO_ROOT / "data/reference/guideline_migration/coverage_registry.json").read_text(encoding="utf-8")
    )
    hyperkalemia = migration_rule_index(registry)["hyperkalemia_raas_triple"]
    assert hyperkalemia.get("migration_status") == "catalog_retired"

    patient = {
        "age": 72,
        "conditions": ["Hypertension", "Chronic kidney disease stage 3"],
        "labs": {"potassium": 5.2, "egfr": 48},
    }
    routes = resolve_active_routes(patient["conditions"], patient)
    medications = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        result = build_guideline_gaps_production(medications=medications, patient=patient)

    hyperkalemia_entries = [
        item for item in result.findings if item.get("rule_id") == "hyperkalemia_raas_triple"
    ]
    assert len(hyperkalemia_entries) == 1
    assert hyperkalemia_entries[0].get("match_type") == "governed_guideline_criterion"
    assert result.governed_runtime.get("enabled") is True


def test_hyperkalemia_missing_snapshot_suppresses_catalog_without_fallback(monkeypatch):
    from backend.services.evidence.condition_router import resolve_active_routes
    from backend.services.knowledge.snapshot import active_knowledge_snapshot

    monkeypatch.setenv(GOVERNED_HYPERKALEMIA_SHADOW_ENV, "1")
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    active_knowledge_snapshot.cache_clear()

    patient = {
        "age": 72,
        "conditions": ["Hypertension", "Chronic kidney disease stage 3"],
        "labs": {"potassium": 5.2, "egfr": 48},
    }
    routes = resolve_active_routes(patient["conditions"], patient)
    medications = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        result = build_guideline_gaps_production(medications=medications, patient=patient)

    hyperkalemia_entries = [
        item for item in result.findings if item.get("rule_id") == "hyperkalemia_raas_triple"
    ]
    assert hyperkalemia_entries == []
    runtime = result.governed_runtime.get("hyperkalemia_raas_triple") or {}
    assert runtime.get("reason") == "criterion_unavailable_in_active_snapshot"
    active_knowledge_snapshot.cache_clear()
