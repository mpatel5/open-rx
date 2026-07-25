"""Wiring and validation tests for the canonical Clinical Intelligence registry."""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

from backend.services.intelligence.context import ClinicalIntelligenceResult
from backend.services.intelligence.pipeline import ClinicalIntelligencePipeline
from backend.services.intelligence.registry import (
    CLINICAL_INTELLIGENCE_REGISTRY,
    FINDING_EMITTING_FAMILIES,
    GENERATOR_PENDING_REPORT_FAMILIES,
    HEPATIC_OVERRIDE_REPORT_ATTRIBUTE,
    NON_FINDING_EMITTING_FAMILIES,
    PENDING_WIRING_FAMILIES,
    implemented_registry_entries,
    registry_entries,
    render_registry_markdown_table,
    stage_trace_for,
    validate_clinical_intelligence_registry,
)


def test_validate_clinical_intelligence_registry_passes():
    validate_clinical_intelligence_registry()


def test_registry_covers_all_ci_families():
    validate_clinical_intelligence_registry()
    assert len(CLINICAL_INTELLIGENCE_REGISTRY) == 12
    assert {entry.finding_family for entry in registry_entries()} == set(CLINICAL_INTELLIGENCE_REGISTRY)
    assert PENDING_WIRING_FAMILIES <= set(CLINICAL_INTELLIGENCE_REGISTRY)


@pytest.mark.parametrize("entry", implemented_registry_entries(), ids=lambda entry: entry.finding_family)
def test_registry_producer_module_exists(entry):
    module = __import__(entry.producer_module, fromlist=["__name__"])
    assert module.__name__ == entry.producer_module


@pytest.mark.parametrize("entry", implemented_registry_entries(), ids=lambda entry: entry.finding_family)
def test_registry_stage_module_exists(entry):
    module = __import__(entry.stage_module, fromlist=["__name__"])
    assert module.__name__ == entry.stage_module


def test_pipeline_includes_registered_stages():
    source = inspect.getsource(ClinicalIntelligencePipeline.run)
    for entry in implemented_registry_entries():
        assert f'trace.append("{stage_trace_for(entry)}")' in source


def test_ci_result_exposes_registered_report_attributes():
    result_fields = {field.name for field in ClinicalIntelligenceResult.__dataclass_fields__.values()}
    for entry in implemented_registry_entries():
        assert entry.report_attribute in result_fields
    assert HEPATIC_OVERRIDE_REPORT_ATTRIBUTE in result_fields


def _ci_result_attribute_reads(source: str) -> set[str]:
    tree = ast.parse(source)
    attributes: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        if isinstance(node.value, ast.Name) and node.value.id == "ci_result":
            attributes.add(node.attr)
    return attributes


def test_generator_reads_registered_reports_from_ci_result():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    ci_attrs = _ci_result_attribute_reads(source)
    for entry in implemented_registry_entries():
        if entry.finding_family in GENERATOR_PENDING_REPORT_FAMILIES:
            continue
        assert entry.report_attribute in ci_attrs, (
            f"generator must read ci_result.{entry.report_attribute} for {entry.finding_family}"
        )


def test_no_registered_family_has_multiple_producers():
    producers = [entry.producer_module for entry in registry_entries()]
    assert len(producers) == len(set(producers))


def test_registry_markdown_table_lists_every_family():
    table = render_registry_markdown_table()
    for entry in registry_entries():
        assert entry.finding_family in table
        assert entry.producer_module in table
        assert entry.stage_module in table
        assert entry.report_attribute in table


def test_registry_has_no_legacy_or_safety_namespace_references():
    for entry in registry_entries():
        assert "legacy_adapter" not in entry.producer_module
        assert "legacy_adapter" not in entry.stage_module
        assert "services.safety" not in entry.producer_module
        assert "services.safety" not in entry.stage_module


def test_safety_package_absent():
    repo_root = Path(__file__).resolve().parents[1]
    assert not (repo_root / "backend/services/safety").exists()


def test_finding_emitting_registry_excludes_non_emitting_families():
    assert "duplicate_therapy" in CLINICAL_INTELLIGENCE_REGISTRY
    assert "deprescribing" in CLINICAL_INTELLIGENCE_REGISTRY
    assert NON_FINDING_EMITTING_FAMILIES <= set(CLINICAL_INTELLIGENCE_REGISTRY)
    assert "duplicate_therapy" not in FINDING_EMITTING_FAMILIES
    assert "deprescribing" in FINDING_EMITTING_FAMILIES
    assert "guideline_gaps" in FINDING_EMITTING_FAMILIES
    assert len(FINDING_EMITTING_FAMILIES) == 11


def test_migration_doc_points_at_canonical_registry():
    doc = (Path(__file__).resolve().parents[1] / "docs/clinical-intelligence-migration.md").read_text()
    assert "backend/services/intelligence/registry.py" in doc
    assert "CLINICAL_INTELLIGENCE_REGISTRY" in doc
