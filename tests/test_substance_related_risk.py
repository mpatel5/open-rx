"""Contract, runtime, and hardcoding-guard tests for substance_related_risk."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend.services.intelligence.families.substance_related_risk import (
    evaluate_substance_related_risk_findings,
)
from backend.services.intelligence.registry import validate_clinical_intelligence_registry
from backend.services.knowledge.snapshot import _load_snapshot, active_knowledge_snapshot
from backend.services.knowledge.substance_related_risk.evaluator import (
    evaluate_substance_related_risk_criteria,
)
from backend.services.knowledge.substance_related_risk.registry import SubstanceRiskRegistry
from backend.services.knowledge.substance_related_risk.screening_evaluator import (
    evaluate_screening_instruments,
)
from backend.services.knowledge.substance_related_risk.validation import (
    validate_substance_risk_snapshot,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_SNAPSHOT_ID = "snap_2026_08_substance_related_risk_v1"
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots" / "snapshots" / _SNAPSHOT_ID
_DETECTOR_ROOT = _REPO_ROOT / "backend" / "services" / "knowledge" / "substance_related_risk"
_FAMILY_ROOT = _REPO_ROOT / "backend" / "services" / "intelligence" / "families" / "substance_related_risk.py"
_STAGE_ROOT = _REPO_ROOT / "backend" / "services" / "intelligence" / "stages" / "substance_related_risk.py"
_DETECTOR_SCAN_PATHS = (
    _DETECTOR_ROOT / "evaluator.py",
    _DETECTOR_ROOT / "trigger_evaluator.py",
    _DETECTOR_ROOT / "exposure_normalizer.py",
    _DETECTOR_ROOT / "terminology_registry.py",
    _DETECTOR_ROOT / "registry.py",
    _DETECTOR_ROOT / "modifier_evaluator.py",
    _FAMILY_ROOT,
    _STAGE_ROOT,
)

_FORBIDDEN_CLINICAL_TOKENS = re.compile(
    r"\b(opioid|benzodiazepine|oxycodone|lorazepam|alprazolam|fentanyl|heroin|alcohol use disorder|substance use disorder|addiction)\b",
    re.I,
)


def _combo_medications():
    return [
        {
            "status": "found",
            "raw_name": "oxycodone 5 mg",
            "generic_name": "oxycodone",
            "ingredients": ["oxycodone"],
            "related": {"IN": ["oxycodone"]},
            "related_concepts": ["Opioid Agonist", "Opiate"],
        },
        {
            "status": "found",
            "raw_name": "lorazepam 0.5 mg",
            "generic_name": "lorazepam",
            "ingredients": ["lorazepam"],
            "related": {"IN": ["lorazepam"]},
            "related_concepts": ["Benzodiazepine"],
        },
    ]


@pytest.fixture
def staging_snapshot():
    snapshot = _load_snapshot(_SNAPSHOT_ID)
    assert snapshot is not None
    return snapshot


@pytest.fixture
def parallel_staging_env(monkeypatch):
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", _SNAPSHOT_ID)
    active_knowledge_snapshot.cache_clear()
    yield
    active_knowledge_snapshot.cache_clear()


def test_registry_includes_substance_related_risk_family():
    validate_clinical_intelligence_registry()


def test_staging_snapshot_is_inactive(staging_snapshot):
    assert staging_snapshot.is_active is False


def test_staging_snapshot_passes_validation(staging_snapshot):
    ok, errors = validate_substance_risk_snapshot(staging_snapshot)
    assert ok, errors


def test_inactive_snapshot_produces_no_runtime_findings(staging_snapshot, monkeypatch):
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    monkeypatch.delenv("OPENRX_GOVERNED_PARALLEL", raising=False)
    active_knowledge_snapshot.cache_clear()
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 72, "sex": "female"},
        medications=_combo_medications(),
        snapshot=staging_snapshot,
    )
  # inactive snapshot criteria are technically_validated, not active
    assert findings == []


def test_parallel_staging_emits_traceable_finding(parallel_staging_env):
    findings, report = evaluate_substance_related_risk_findings(
        patient={"age": 72, "sex": "female"},
        medications=_combo_medications(),
    )
    assert report["finding_count"] == 1
    finding = findings[0]
    extra = finding.extra or {}
    assert extra["knowledge_snapshot_id"] == _SNAPSHOT_ID
    assert extra["structured_criterion_id"] == "crit_src_concurrent_cns_depressant_exposure"
    assert extra["finding_kind"] == "combination_safety"
    assert extra["source_document_id"]
    assert extra["source_version"]
    assert extra["source_passage"]
    assert extra["matched_exposures"]
    assert extra["evidence_refs"]
    assert extra["source_recommendations"]
    assert finding.evidence
    assert "substance_use_disorder" not in json.dumps(extra).lower()
    assert "addiction" not in (finding.headline or "").lower()


def test_positive_and_negative_test_cases(parallel_staging_env, staging_snapshot):
    positive = json.loads(
        (_SNAPSHOT_ROOT / "test_cases" / "tc_concurrent_cns_depressant_positive.json").read_text()
    )
    negative = json.loads(
        (_SNAPSHOT_ROOT / "test_cases" / "tc_concurrent_cns_depressant_negative.json").read_text()
    )
    pos_findings = evaluate_substance_related_risk_criteria(
        patient=positive["patient"],
        medications=positive["medications"],
        snapshot=staging_snapshot,
    )
    neg_findings = evaluate_substance_related_risk_criteria(
        patient=negative["patient"],
        medications=negative["medications"],
        snapshot=staging_snapshot,
    )
    assert bool(pos_findings) is positive["expected_match"]
    assert bool(neg_findings) is negative["expected_match"]


def test_screening_result_is_not_diagnosis(parallel_staging_env, staging_snapshot):
    registry = SubstanceRiskRegistry.from_snapshot(staging_snapshot)
    assert registry is not None
    results = evaluate_screening_instruments(
        responses={"assist_q1": "weekly"},
        registry=registry,
    )
    assert len(results) == 1
    assert results[0]["result_kind"] == "validated_screening_result"
    assert results[0]["emits_diagnosis"] is False
    assert "diagnosis" not in results[0]


@pytest.mark.parametrize(
    "mutator,expected_error_prefix",
    [
        (lambda snap: _remove_evidence_refs(snap), "criterion_missing_evidence"),
        (lambda snap: _remove_outcome_evidence(snap), "outcome_missing_evidence"),
        (lambda snap: _remove_recommendation_evidence(snap), "recommendation_missing_evidence"),
        (lambda snap: _unknown_recommendation_ref(snap), "criterion_unknown_recommendation"),
        (lambda snap: _unknown_entity_group_ref(snap), "criterion_unknown_entity_group"),
        (lambda snap: _empty_entity_group_members(snap), "entity_group_missing_members"),
    ],
)
def test_validation_failures(mutator, expected_error_prefix, staging_snapshot):
    snapshot = mutator(staging_snapshot)
    ok, errors = validate_substance_risk_snapshot(snapshot)
    assert not ok
    assert any(error.startswith(expected_error_prefix) for error in errors)


def test_detector_modules_contain_no_hardcoded_clinical_rules():
    violations: list[str] = []
    for path in _DETECTOR_SCAN_PATHS:
        source = path.read_text()
        if _FORBIDDEN_CLINICAL_TOKENS.search(source):
            violations.append(str(path.relative_to(_REPO_ROOT)))
    assert violations == []


def _remove_evidence_refs(snapshot):
    criteria = [dict(item) for item in snapshot.criteria]
    criteria[0]["evidence_refs"] = []
    return _replace_snapshot_fields(snapshot, criteria=criteria)


def _remove_outcome_evidence(snapshot):
    criteria = [dict(item) for item in snapshot.criteria]
    criteria[0]["outcomes"] = [{"concept": "respiratory_depression_risk", "evidence_refs": []}]
    return _replace_snapshot_fields(snapshot, criteria=criteria)


def _remove_recommendation_evidence(snapshot):
    recommendations = [dict(item) for item in snapshot.recommendations]
    recommendations[0]["evidence_refs"] = []
    return _replace_snapshot_fields(snapshot, recommendations=recommendations)


def _unknown_recommendation_ref(snapshot):
    criteria = [dict(item) for item in snapshot.criteria]
    criteria[0]["recommendation_refs"] = ["rec_missing"]
    return _replace_snapshot_fields(snapshot, criteria=criteria)


def _unknown_entity_group_ref(snapshot):
    criteria = [dict(item) for item in snapshot.criteria]
    criteria[0]["trigger_expression"] = {
        "all": [{"entity_group_ref": "eg_missing", "minimum_matches": 1}]
    }
    return _replace_snapshot_fields(snapshot, criteria=criteria)


def _empty_entity_group_members(snapshot):
    groups = [dict(item) for item in snapshot.entity_groups]
    groups[0]["members"] = []
    return _replace_snapshot_fields(snapshot, entity_groups=groups)


def _replace_snapshot_fields(snapshot, **kwargs):
    from backend.services.knowledge.snapshot import KnowledgeSnapshot

    payload = {
        "snapshot_id": snapshot.snapshot_id,
        "manifest": snapshot.manifest,
        "criteria": snapshot.criteria,
        "evidence": snapshot.evidence,
        "policy_snapshot_id": snapshot.policy_snapshot_id,
        "policy_snapshot_hash": snapshot.policy_snapshot_hash,
        "entity_groups": snapshot.entity_groups,
        "recommendations": snapshot.recommendations,
        "screening_instruments": snapshot.screening_instruments,
        "test_cases": snapshot.test_cases,
    }
    payload.update(kwargs)
    return KnowledgeSnapshot(**payload)
