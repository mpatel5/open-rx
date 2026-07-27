"""Tests for bridge-to-source domain promotion (Phase 3.5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.knowledge.bridge_to_source_promotion import (
    load_bridge_criterion_bundle,
    promote_bridge_criterion_to_source_extracted,
    promote_bridge_domain_snapshot,
    update_migration_registry_criterion,
)
from backend.services.knowledge.provenance_policy import is_production_eligible_criterion


@pytest.fixture
def asthma_bridge_bundle():
    try:
        return load_bridge_criterion_bundle(
            clinical_snapshot_id="snap_2026_07_clinical_v1",
            criterion_id="crit_guideline_asthma_ics_controller_gap",
        )
    except (KeyError, ValueError, FileNotFoundError):
        pytest.skip("Bridge criterion unavailable after catalog retirement")


def test_promote_bridge_criterion_produces_source_extracted(asthma_bridge_bundle):
    bridge, evidence = asthma_bridge_bundle
    criterion, evidence_record = promote_bridge_criterion_to_source_extracted(
        bridge,
        evidence,
        snapshot_id="snap_test_asthma_v1",
        source_document_id="guideline:gina_asthma",
        source_section="asthma_controller_therapy",
        validation_record_id="val_asthma_ics_controller_gap",
    )
    assert criterion["id"] == "crit_src_asthma_ics_controller_gap"
    assert criterion["provenanceClassification"] == "source_extracted"
    assert criterion["compatibilityBridge"] is False
    assert evidence_record["id"].startswith("ev_src_")


def test_promote_asthma_domain_snapshot(tmp_path, asthma_bridge_bundle):
    bridge, evidence = asthma_bridge_bundle
    evidence = {**evidence, "retrievedAt": "2026-01-01T00:00:00Z"}
    evidence_by_id = {str(bridge["evidenceIds"][0]): evidence}
    snapshot_id = "snap_2026_08_guideline_asthma_v1"
    snapshot_root = tmp_path / "knowledge_snapshots"
    path = promote_bridge_domain_snapshot(
        snapshot_id=snapshot_id,
        bridge_criteria=[bridge],
        evidence_by_id=evidence_by_id,
        source_document_id="guideline:gina_asthma",
        source_section="asthma_controller_therapy",
        validation_record_id="val_asthma_ics_controller_gap",
        description="Asthma ICS controller gap — bridge to source promotion",
        snapshot_root=snapshot_root,
    )
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["snapshot_id"] == snapshot_id
    criterion = json.loads(
        (path / "criteria" / "crit_src_asthma_ics_controller_gap.json").read_text(encoding="utf-8"),
    )
    assert criterion["routeId"] == "asthma"
    assert criterion["sourceAuthoritative"] is True


def test_update_migration_registry_criterion(tmp_path, asthma_bridge_bundle):
    registry_path = tmp_path / "coverage_registry.json"
    registry_path.write_text(
        json.dumps({
            "registry_version": "3",
            "rules": [{
                "rule_id": "asthma_ics_controller_gap",
                "governed_criterion_id": "crit_guideline_asthma_ics_controller_gap",
                "migration_status": "catalog_retired",
                "parity": {"status": "passing", "passed": True},
            }],
        }),
        encoding="utf-8",
    )
    update_migration_registry_criterion(
        registry_path,
        rule_id="asthma_ics_controller_gap",
        governed_criterion_id="crit_src_asthma_ics_controller_gap",
    )
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    rule = payload["rules"][0]
    assert rule["governed_criterion_id"] == "crit_src_asthma_ics_controller_gap"
    assert rule["migration_status"] == "catalog_retired"


def test_promote_configured_bridge_domains_updates_registry(tmp_path, monkeypatch):
    from backend.services.knowledge import bridge_to_source_promotion as promotion_mod
    from backend.services.knowledge.bridge_to_source_promotion import promote_configured_bridge_domains

    original_load = promotion_mod.load_bridge_criterion_bundle

    def _load_with_retrieved_at(**kwargs):
        bridge, evidence = original_load(**kwargs)
        return bridge, {**evidence, "retrievedAt": "2026-01-01T00:00:00Z"}

    monkeypatch.setattr(promotion_mod, "load_bridge_criterion_bundle", _load_with_retrieved_at)

    registry_path = tmp_path / "coverage_registry.json"
    registry_path.write_text(
        json.dumps({
            "registry_version": "3",
            "rules": [
                {"rule_id": "lipid_ascvd_statin_gap", "governed_criterion_id": "crit_guideline_lipid_ascvd_statin_gap"},
            ],
        }),
        encoding="utf-8",
    )
    snapshot_root = tmp_path / "knowledge_snapshots"
    promote_configured_bridge_domains(
        snapshot_root=snapshot_root,
        registry_path=registry_path,
        skip_existing_snapshots=False,
        domain_snapshot_ids=["snap_2026_08_guideline_lipids_v1"],
    )
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    by_id = {rule["rule_id"]: rule["governed_criterion_id"] for rule in payload["rules"]}
    assert by_id["lipid_ascvd_statin_gap"] == "crit_src_lipid_ascvd_statin_gap"
    assert (snapshot_root / "snapshots" / "snap_2026_08_guideline_lipids_v1" / "manifest.json").exists()
