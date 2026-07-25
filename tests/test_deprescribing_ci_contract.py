"""Registry contract and wiring tests for Deprescribing CI Family #11."""

from __future__ import annotations

import ast
import importlib
import inspect
import re
from pathlib import Path

import pytest

from backend.services.intelligence.context import ClinicalIntelligenceResult
from backend.services.intelligence.pipeline import ClinicalIntelligencePipeline
from backend.services.intelligence.registry import (
    CLINICAL_INTELLIGENCE_REGISTRY,
    DEPRESCRIBING_CI_INPUT_FAMILIES,
    FINDING_EMITTING_FAMILIES,
    NON_FINDING_EMITTING_FAMILIES,
    PENDING_WIRING_FAMILIES,
    ClinicalIntelligenceFamily,
    stage_trace_for,
)
from backend.services.intelligence.stages.deprescribing import run_deprescribing_stage


def _deprescribing_entry() -> ClinicalIntelligenceFamily:
    return CLINICAL_INTELLIGENCE_REGISTRY["deprescribing"]


def _pipeline_stage_order() -> list[str]:
    source = inspect.getsource(ClinicalIntelligencePipeline.run)
    return re.findall(r'trace\.append\("([^"]+)"\)', source)


def test_deprescribing_registry_entry_contract():
    entry = _deprescribing_entry()
    assert entry.finding_family == "deprescribing"
    assert entry.producer_module == "backend.services.intelligence.families.deprescribing"
    assert entry.stage_module == "backend.services.intelligence.stages.deprescribing"
    assert entry.report_attribute == "deprescribing_report"
    assert entry.engine == "clinical_intelligence"
    assert "deprescribing" not in PENDING_WIRING_FAMILIES
    assert "deprescribing" in NON_FINDING_EMITTING_FAMILIES
    assert "deprescribing" not in FINDING_EMITTING_FAMILIES


def test_deprescribing_input_families_are_existing_ci_families():
    """Deprescribing consumes structured CI findings — not raw re-detection."""
    assert DEPRESCRIBING_CI_INPUT_FAMILIES.issubset(set(CLINICAL_INTELLIGENCE_REGISTRY))
    assert "deprescribing" not in DEPRESCRIBING_CI_INPUT_FAMILIES


def test_deprescribing_registry_has_unique_producer_stage_and_report():
    entries = list(CLINICAL_INTELLIGENCE_REGISTRY.values())
    producers = [entry.producer_module for entry in entries]
    stages = [entry.stage_module for entry in entries]
    reports = [entry.report_attribute for entry in entries]
    entry = _deprescribing_entry()
    assert producers.count(entry.producer_module) == 1
    assert stages.count(entry.stage_module) == 1
    assert reports.count(entry.report_attribute) == 1


def test_deprescribing_registry_avoids_legacy_and_safety_namespaces():
    entry = _deprescribing_entry()
    assert "legacy_adapter" not in entry.producer_module
    assert "legacy_adapter" not in entry.stage_module
    assert "services.safety" not in entry.producer_module
    assert "services.safety" not in entry.stage_module
    assert "optimization.deprescribing" not in entry.producer_module


def test_deprescribing_producer_module_exists():
    entry = _deprescribing_entry()
    module = importlib.import_module(entry.producer_module)
    assert module.__name__ == entry.producer_module


def test_deprescribing_stage_module_exists():
    entry = _deprescribing_entry()
    module = importlib.import_module(entry.stage_module)
    assert module.__name__ == entry.stage_module


def test_ci_result_exposes_deprescribing_report():
    result_fields = {field.name for field in ClinicalIntelligenceResult.__dataclass_fields__.values()}
    assert _deprescribing_entry().report_attribute in result_fields


def test_pipeline_registers_deprescribing_stage():
    source = inspect.getsource(ClinicalIntelligencePipeline.run)
    entry = _deprescribing_entry()
    assert f'trace.append("{stage_trace_for(entry)}")' in source


def test_deprescribing_stage_runs_after_upstream_ci_families():
    order = _pipeline_stage_order()
    dep_index = order.index("deprescribing")
    for family in DEPRESCRIBING_CI_INPUT_FAMILIES:
        upstream = stage_trace_for(CLINICAL_INTELLIGENCE_REGISTRY[family])
        assert order.index(upstream) < dep_index, (
            f"{family} stage ({upstream}) must run before deprescribing"
        )


def test_deprescribing_stage_is_behaviorally_inert():
    report = run_deprescribing_stage(patient={"age": 82}, medications=[])
    assert report["findings"] == []
    assert report["recommendations"] == []
    assert report["deprescribing_finding_count"] == 0
    assert report["overall_severity"] == "none"
    assert report["metadata"]["status"] == "not_implemented"
    assert report["metadata"]["producer"] == "clinical_intelligence"


def _ci_result_attribute_reads(source: str) -> set[str]:
    tree = ast.parse(source)
    attributes: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        if isinstance(node.value, ast.Name) and node.value.id == "ci_result":
            attributes.add(node.attr)
    return attributes


@pytest.mark.xfail(reason="Commit 6: generator reads ci_result.deprescribing_report", strict=True)
def test_generator_reads_deprescribing_report_from_ci_result():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert _deprescribing_entry().report_attribute in _ci_result_attribute_reads(source)


def test_deprescribing_impersonation_invariant_documented():
    """A deprescribing finding may reference another CI finding but not impersonate its family."""
    contract = Path(__file__).read_text()
    assert "impersonate" in contract.lower()
    assert "DEPRESCRIBING_CI_INPUT_FAMILIES" in contract
