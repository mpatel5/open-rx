"""Phase 3.1d — governed guideline migration coverage registry tests."""

from __future__ import annotations

from backend.reference_db import load_guideline_optimizer_rules_catalog
from backend.services.knowledge.guideline_migration_registry import (
    catalog_skip_rule_ids,
    governed_authoritative_rule_ids,
    load_migration_coverage_registry,
    migration_coverage_summary,
    migration_rule_index,
    parity_for_rule,
    parity_passing_rule_ids,
    validate_migration_coverage_registry,
)
from backend.services.knowledge.guideline_parity import AF_ANTICOAGULATION_GAP_RULE_ID


def test_registry_covers_all_catalog_rules():
    catalog = load_guideline_optimizer_rules_catalog()
    registry = load_migration_coverage_registry()
    catalog_ids = {rule["rule_id"] for rule in catalog.get("rules") or []}
    registry_ids = set(migration_rule_index(registry))
    assert catalog_ids == set()
    assert registry_ids


def test_registry_validation_reflects_retired_catalog():
    ok, gaps = validate_migration_coverage_registry()
    catalog = load_guideline_optimizer_rules_catalog()
    if not catalog.get("rules"):
        assert not ok
        assert any("unknown_registry_rules" in gap for gap in gaps)
    else:
        assert ok, gaps


def test_all_catalog_rules_are_retired():
    registry = load_migration_coverage_registry()
    for rule_id, entry in migration_rule_index(registry).items():
        assert entry["migration_status"] == "catalog_retired", rule_id
        assert entry["catalog_runtime_skipped_when_authoritative"] is True
        parity = entry["parity"]
        assert parity["status"] == "passing"
        assert parity["passed"] is True


def test_af_slice_has_passing_parity_and_governed_criterion():
    registry = load_migration_coverage_registry()
    af = migration_rule_index(registry)[AF_ANTICOAGULATION_GAP_RULE_ID]
    assert af["governed_criterion_id"].startswith("crit_src_4_2_1_oral_anticoagulation")
    parity = parity_for_rule(AF_ANTICOAGULATION_GAP_RULE_ID, registry)
    assert parity["status"] == "passing"
    assert parity["passed"] is True


def test_catalog_skip_ids_match_retired_rules():
    registry = load_migration_coverage_registry()
    assert catalog_skip_rule_ids(registry) == set(migration_rule_index(registry))


def test_migration_coverage_summary_complete():
    summary = migration_coverage_summary()
    assert summary["rule_count"] == 15
    assert summary["catalog_retired_count"] == 15
    assert summary["governed_authoritative_count"] == 0
    assert summary["catalog_only_count"] == 0
    assert summary["parity_passing_count"] == 15
    assert summary["recommended_next_domain"] is None


def test_parity_passing_rule_ids_match_retired_rules():
    registry = load_migration_coverage_registry()
    assert parity_passing_rule_ids(registry) == set(migration_rule_index(registry))


def test_hyperkalemia_retired_with_source_extracted_criterion():
    registry = load_migration_coverage_registry()
    hyperkalemia = migration_rule_index(registry)["hyperkalemia_raas_triple"]
    assert hyperkalemia["clinical_domain"] == "hyperkalemia"
    assert hyperkalemia["governed_criterion_id"] == "crit_src_hyperkalemia_raas_triple"
    assert hyperkalemia["runtime_authority_flag"] == "OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA"


def test_bridge_promoted_rules_use_source_extracted_criterion_ids():
    registry = load_migration_coverage_registry()
    for rule_id, entry in migration_rule_index(registry).items():
        governed_id = entry["governed_criterion_id"]
        if rule_id == AF_ANTICOAGULATION_GAP_RULE_ID:
            assert governed_id.startswith("crit_src_4_2_1_oral_anticoagulation")
        else:
            assert governed_id.startswith("crit_src_"), rule_id
