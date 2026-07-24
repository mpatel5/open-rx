"""Tests for governed knowledge snapshot invariant 8."""

import json
import os
from pathlib import Path

import pytest

from backend.services.knowledge.expression_evaluator import evaluate_expression
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.report_sanitizer import apply_governed_clinical_policy
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    active_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.models.structured_criterion import CriterionExpression


@pytest.fixture(autouse=True)
def _reset_snapshot_pointer(tmp_path, monkeypatch):
    snap_root = tmp_path / "knowledge_snapshots"
    snap_root.mkdir()
    (snap_root / "policy_snapshots").mkdir()
    (snap_root / "snapshots" / "test_snap").mkdir(parents=True)
    (snap_root / "active.json").write_text(json.dumps({
        "active_snapshot_id": None,
        "active_policy_snapshot_id": "clinical_policy_v1",
    }))
    policy_payload = {
        "policy_snapshot_id": "clinical_policy_v1",
        "severity_policy_version": "source_strength_v1",
        "severity_mapping": {
            "patterns": [{"pattern": "\\bcontraindicated\\b", "flags": "i", "severity": "high"}],
            "legacy_severity_map": {"major": "high", "low": "low"},
            "default_severity": "medium",
        },
        "source_conflict_policy": {"resolution": "surface_conflict"},
    }
    (snap_root / "policy_snapshots" / "clinical_policy_v1.json").write_text(json.dumps(policy_payload))
    manifest = {
        "snapshot_id": "test_snap",
        "active": True,
        "policy_snapshot_id": "clinical_policy_v1",
    }
    (snap_root / "snapshots" / "test_snap" / "manifest.json").write_text(json.dumps(manifest))
    criterion = {
        "id": "crit_metformin_egfr30",
        "knowledgeSnapshotId": "test_snap",
        "subjectCodes": [{"system": "rxnorm", "code": "6809", "display": "metformin"}],
        "criterionType": "renal_contraindication",
        "applicability": {
            "kind": "comparison",
            "factType": "lab",
            "code": "egfr",
            "operator": "<",
            "value": 30,
            "unit": "mL/min/1.73m2",
        },
        "sourceAction": "Avoid metformin when eGFR is below 30 mL/min/1.73m2.",
        "sourceLanguage": "Metformin is contraindicated in patients with an eGFR below 30.",
        "evidenceIds": ["ev_dailymed_metformin"],
        "lifecycleStatus": "active",
        "validationMethod": "human_pharmacist_review",
        "sourceStrength": "contraindicated",
    }
    (snap_root / "snapshots" / "test_snap" / "criteria").mkdir()
    (snap_root / "snapshots" / "test_snap" / "evidence").mkdir()
    evidence = {
        "id": "ev_dailymed_metformin",
        "sourceType": "dailymed_label",
        "sourceTitle": "FDA DailyMed — Metformin",
        "excerpt": "Metformin is contraindicated in patients with an eGFR below 30.",
        "canonicalUrl": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=metformin",
    }
    (snap_root / "snapshots" / "test_snap" / "evidence" / "ev_dailymed_metformin.json").write_text(
        json.dumps(evidence)
    )
    (snap_root / "snapshots" / "test_snap" / "criteria" / "crit_metformin_egfr30.json").write_text(
        json.dumps(criterion)
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        snap_root,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._ACTIVE_POINTER",
        snap_root / "active.json",
    )
    monkeypatch.setattr(
        "backend.services.knowledge.policy_loader._POLICY_ROOT",
        snap_root / "policy_snapshots",
    )
    monkeypatch.setattr(
        "backend.services.knowledge.policy_loader._ACTIVE_POINTER",
        snap_root / "active.json",
    )
    from backend.services.knowledge.policy_loader import clear_policy_cache
    clear_policy_cache()
    deactivate_knowledge_snapshot()
    yield
    deactivate_knowledge_snapshot()
    clear_policy_cache()


def test_no_active_snapshot_produces_zero_governed_findings():
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 28}, "conditions": ["diabetes"]},
        medications=[{"generic_name": "metformin", "rxcui": "6809"}],
    )
    assert findings == []


def test_active_snapshot_evaluates_structured_criterion():
    activate_knowledge_snapshot("test_snap")
    assert active_knowledge_snapshot() is not None
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 28}, "conditions": ["diabetes"]},
        medications=[{"generic_name": "metformin", "rxcui": "6809"}],
    )
    assert len(findings) == 1
    assert findings[0].finding_id == "crit_metformin_egfr30"
    assert findings[0].evidence[0].reference_url.startswith("https://dailymed")


def test_active_snapshot_skips_when_medication_not_on_regimen():
    activate_knowledge_snapshot("test_snap")
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 28}, "conditions": ["diabetes"]},
        medications=[{"generic_name": "lisinopril", "rxcui": "29046"}],
    )
    assert findings == []


def test_expression_evaluator_comparison():
    expr = CriterionExpression(
        kind="comparison",
        factType="lab",
        code="egfr",
        operator="<",
        value=30,
    )
    assert evaluate_expression(expr, {"lab": [{"code": "egfr", "value": 28}]}) is True
    assert evaluate_expression(expr, {"lab": [{"code": "egfr", "value": 45}]}) is False


def test_report_sanitizer_zeros_clinical_outputs_without_snapshot(monkeypatch):
    monkeypatch.setenv("OPENRX_REQUIRE_GOVERNED_KNOWLEDGE", "1")
    sanitized = apply_governed_clinical_policy({
        "findings_catalog": {"X": {"finding_id": "X"}},
        "recommendation_registry": {"recommendations": [{"id": "REC-001"}]},
        "executive_summary": {"urgent_findings": 3},
    })
    assert sanitized["findings_catalog"] == {}
    assert sanitized["recommendation_registry"]["recommendations"] == []
    assert sanitized["governed_clinical_state"] == "no_active_knowledge_snapshot"
