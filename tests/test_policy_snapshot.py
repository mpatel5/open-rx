"""Tests for governed clinical-policy snapshots."""

import json

import pytest

from backend.services.findings.source_conflict_policy import (
    classify_source_agreement,
    conflict_label,
    source_conflict_policy_version,
)
from backend.services.findings.source_strength_policy import (
    map_source_strength_to_severity,
    severity_policy_version,
)
from backend.services.knowledge.policy_loader import (
    active_clinical_policy_snapshot,
    clear_policy_cache,
)
from backend.services.knowledge.snapshot import deactivate_clinical_policy_snapshot


@pytest.fixture(autouse=True)
def _policy_snapshot(tmp_path, monkeypatch):
    root = tmp_path / "knowledge_snapshots"
    (root / "policy_snapshots").mkdir(parents=True)
    policy = {
        "policy_snapshot_id": "clinical_policy_v1",
        "severity_policy_version": "source_strength_v1",
        "source_conflict_policy_version": "hierarchy_v1",
        "severity_mapping": {
            "patterns": [
                {"pattern": "\\bcontraindicated\\b", "flags": "i", "severity": "high"},
            ],
            "legacy_severity_map": {"major": "high"},
            "default_severity": "medium",
        },
        "source_hierarchy": [
            {"rank": 1, "source_type": "dailymed_label", "label": "FDA labeling"},
            {"rank": 2, "source_type": "guideline_rag", "label": "Guideline"},
        ],
        "source_conflict_policy": {
            "resolution": "surface_conflict",
            "conflict_label": "Source conflict requiring clinician judgment",
        },
    }
    (root / "policy_snapshots" / "clinical_policy_v1.json").write_text(json.dumps(policy))
    (root / "active.json").write_text(json.dumps({"active_policy_snapshot_id": "clinical_policy_v1"}))
    monkeypatch.setattr("backend.services.knowledge.policy_loader._POLICY_ROOT", root / "policy_snapshots")
    monkeypatch.setattr("backend.services.knowledge.policy_loader._ACTIVE_POINTER", root / "active.json")
    monkeypatch.setattr("backend.services.knowledge.snapshot._ACTIVE_POINTER", root / "active.json")
    clear_policy_cache()
    yield
    (root / "active.json").write_text(json.dumps({"active_policy_snapshot_id": "clinical_policy_v1"}))
    clear_policy_cache()


def test_severity_mapping_loads_from_policy_snapshot():
    assert active_clinical_policy_snapshot() is not None
    assert map_source_strength_to_severity("contraindicated") == "high"
    assert severity_policy_version() == "source_strength_v1"


def test_severity_returns_none_without_active_policy():
    deactivate_clinical_policy_snapshot()
    assert map_source_strength_to_severity("contraindicated") is None


def test_source_conflict_policy_surfaces_conflict():
    agreement, note = classify_source_agreement([
        {"sourceTitle": "FDA labeling", "sourceAction": "Avoid combination."},
        {"sourceTitle": "Guideline", "sourceAction": "Continue with monitoring."},
    ])
    assert agreement == "conflicting"
    assert conflict_label() in (note or "")
    assert source_conflict_policy_version() == "hierarchy_v1"
