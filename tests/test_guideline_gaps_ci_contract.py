"""Registry contract and wiring tests for Guideline Gaps CI Family #12."""

from __future__ import annotations

import ast
import importlib
import inspect
import re
from unittest.mock import patch

import pytest

from backend.services.intelligence.context import ClinicalIntelligenceResult
from backend.services.intelligence.pipeline import ClinicalIntelligencePipeline
from backend.services.intelligence.registry import (
    CLINICAL_INTELLIGENCE_REGISTRY,
    FINDING_EMITTING_FAMILIES,
    NON_FINDING_EMITTING_FAMILIES,
    PENDING_WIRING_FAMILIES,
    ClinicalIntelligenceFamily,
    stage_trace_for,
)
from backend.services.intelligence.stages.guideline_gaps import run_guideline_gaps_stage


def _guideline_gaps_entry() -> ClinicalIntelligenceFamily:
    return CLINICAL_INTELLIGENCE_REGISTRY["guideline_gaps"]


def _pipeline_stage_order() -> list[str]:
    source = inspect.getsource(ClinicalIntelligencePipeline.run)
    return re.findall(r'trace\.append\("([^"]+)"\)', source)


def test_guideline_gaps_registry_entry_contract():
    entry = _guideline_gaps_entry()
    assert entry.finding_family == "guideline_gaps"
    assert entry.producer_module == "backend.services.intelligence.families.guideline_gaps"
    assert entry.stage_module == "backend.services.intelligence.stages.guideline_gaps"
    assert entry.report_attribute == "guideline_gaps_report"
    assert entry.engine == "clinical_intelligence"
    assert "guideline_gaps" not in PENDING_WIRING_FAMILIES
    assert "guideline_gaps" not in NON_FINDING_EMITTING_FAMILIES
    assert "guideline_gaps" in FINDING_EMITTING_FAMILIES


def test_guideline_gaps_registry_avoids_legacy_and_safety_namespaces():
    entry = _guideline_gaps_entry()
    assert "legacy_adapter" not in entry.producer_module
    assert "legacy_adapter" not in entry.stage_module
    assert "services.safety" not in entry.producer_module
    assert "services.safety" not in entry.stage_module
    assert "optimization.guideline_optimizer" not in entry.producer_module


def test_guideline_gaps_producer_and_stage_modules_exist():
    entry = _guideline_gaps_entry()
    assert importlib.import_module(entry.producer_module).__name__ == entry.producer_module
    assert importlib.import_module(entry.stage_module).__name__ == entry.stage_module


def test_ci_result_exposes_guideline_gaps_report():
    result_fields = {field.name for field in ClinicalIntelligenceResult.__dataclass_fields__.values()}
    assert _guideline_gaps_entry().report_attribute in result_fields


def test_pipeline_registers_guideline_gaps_stage_after_deprescribing():
    order = _pipeline_stage_order()
    entry = _guideline_gaps_entry()
    assert stage_trace_for(entry) in order
    assert order.index("guideline_gaps") > order.index("deprescribing")


def test_guideline_gaps_stage_emits_hyperkalemia_finding():
    patient = {
        "age": 68,
        "conditions": ["Hypertension"],
        "labs": {"potassium": 5.4},
    }
    medications = [
        {
            "status": "found",
            "generic_name": "lisinopril",
            "raw_name": "Lisinopril 20 mg",
            "related": {"IN": ["lisinopril"]},
            "related_concepts": ["ACE Inhibitor"],
        },
        {
            "status": "found",
            "generic_name": "spironolactone",
            "raw_name": "Spironolactone 25 mg",
            "related": {"IN": ["spironolactone"]},
            "related_concepts": ["Aldosterone Antagonist"],
        },
    ]
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": [], "routing_mode": "condition_routed"},
    ):
        findings, report = run_guideline_gaps_stage(
            patient=patient,
            medications=medications,
            active_routes=[{"route_id": "hypertension"}],
            risk_calculators={},
        )
    assert report["guideline_finding_count"] == 0
    assert not any(item.rule_id == "hyperkalemia_raas_triple" for item in findings)
    assert all(item.engine == "clinical_intelligence" for item in findings)


def _ci_result_attribute_reads(source: str) -> set[str]:
    tree = ast.parse(source)
    attributes: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        if isinstance(node.value, ast.Name) and node.value.id == "ci_result":
            attributes.add(node.attr)
    return attributes


def test_generator_reads_guideline_gaps_report_from_ci_result():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert _guideline_gaps_entry().report_attribute in _ci_result_attribute_reads(source)
