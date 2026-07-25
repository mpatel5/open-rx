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
    assert catalog_ids == registry_ids


def test_registry_validation_passes():
    ok, gaps = validate_migration_coverage_registry()
    assert ok, gaps


def test_af_slice_is_governed_authoritative():
    registry = load_migration_coverage_registry()
    af = migration_rule_index(registry)[AF_ANTICOAGULATION_GAP_RULE_ID]
    assert af["migration_status"] == "governed_authoritative"
    assert af["catalog_runtime_skipped_when_authoritative"] is True
    assert af["governed_criterion_id"].startswith("crit_src_4_2_1_oral_anticoagulation")
    parity = parity_for_rule(AF_ANTICOAGULATION_GAP_RULE_ID, registry)
    assert parity["status"] == "passing"
    assert parity["passed"] is True
    assert parity["lastVerified"] == "2026-07-25"
    assert "tests/test_guideline_gaps_governed_runtime.py" in parity["testSuite"]


def test_catalog_skip_ids_match_governed_authoritative_rules():
    registry = load_migration_coverage_registry()
    assert catalog_skip_rule_ids(registry) == governed_authoritative_rule_ids(registry)
    assert AF_ANTICOAGULATION_GAP_RULE_ID in catalog_skip_rule_ids(registry)


def test_migration_coverage_summary():
    summary = migration_coverage_summary()
    assert summary["rule_count"] == 15
    assert summary["governed_authoritative_count"] == 1
    assert summary["parity_passing_count"] == 1
    assert summary["catalog_only_count"] >= 10
    assert summary["recommended_next_domain"] == "hyperkalemia"


def test_parity_passing_rule_ids_match_governed_authoritative():
    registry = load_migration_coverage_registry()
    assert parity_passing_rule_ids(registry) == governed_authoritative_rule_ids(registry)


def test_hyperkalemia_is_next_recommended_domain_with_shadow_slice():
    registry = load_migration_coverage_registry()
    hyperkalemia = migration_rule_index(registry)["hyperkalemia_raas_triple"]
    assert hyperkalemia["clinical_domain"] == "hyperkalemia"
    assert hyperkalemia["migration_status"] == "shadow"
    assert hyperkalemia["runtime_authority_flag"] == "OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA"
    assert hyperkalemia["catalog_runtime_skipped_when_authoritative"] is False
    parity = hyperkalemia["parity"]
    assert parity["status"] == "helpers_available"
    assert parity["passed"] is False
    assert parity["lastVerified"] is None
    assert "tests/test_guideline_gaps_governed_runtime.py" in parity["testSuite"]
