"""Structural tests for deprescribing knowledge catalog and rule schemas."""

from __future__ import annotations

import importlib
import inspect

import pytest

from backend.reference_db import load_deprescribing_rules_catalog
from backend.services.knowledge.deprescribing_catalog import (
    DeprescribingCatalogEntry,
    deprescribing_catalog_entries,
    deprescribing_evidence_defaults,
    deprescribing_rules,
)
from backend.services.knowledge.deprescribing_rules import (
    ACTION_TYPES,
    DeprescribingRule,
    PATIENT_SPECIFIC_RULE_FIELDS,
    SUPPORTED_FRAMEWORKS,
    is_valid_action_type,
)

_FORBIDDEN_IMPORT_MARKERS = (
    "services.clinical.",
    "services.intelligence.",
    "optimization.deprescribing",
    "services.reports.",
)


def test_deprescribing_catalog_rules_retired():
    assert load_deprescribing_rules_catalog().get("rules") == []
    assert not deprescribing_rules()
    assert not deprescribing_catalog_entries()


def test_deprescribing_rule_ids_are_unique_when_present():
    rule_ids = [rule.rule_id for rule in deprescribing_rules()]
    assert len(rule_ids) == len(set(rule_ids))
    raw_ids = [rule["rule_id"] for rule in load_deprescribing_rules_catalog()["rules"]]
    assert len(rule_ids) == len(raw_ids)


@pytest.mark.parametrize(
    "entry",
    deprescribing_catalog_entries() or [pytest.param(None, marks=pytest.mark.skip(reason="catalog retired"))],
    ids=lambda entry: entry.rule.rule_id if entry is not None else "retired",
)
def test_catalog_entry_references_known_source(entry: DeprescribingCatalogEntry):
    assert entry.source
    assert entry.framework in SUPPORTED_FRAMEWORKS or entry.framework == "unknown"
    assert entry.framework_label


@pytest.mark.parametrize(
    "rule",
    deprescribing_rules() or [pytest.param(None, marks=pytest.mark.skip(reason="catalog retired"))],
    ids=lambda rule: rule.rule_id if rule is not None else "retired",
)
def test_catalog_action_types_are_valid(rule: DeprescribingRule):
    assert is_valid_action_type(rule.action_type)
    assert rule.action_type in ACTION_TYPES


@pytest.mark.parametrize(
    "entry",
    deprescribing_catalog_entries() or [pytest.param(None, marks=pytest.mark.skip(reason="catalog retired"))],
    ids=lambda entry: entry.rule.rule_id if entry is not None else "retired",
)
def test_taper_required_rules_include_taper_metadata(entry: DeprescribingCatalogEntry):
    if not entry.rule.taper_required:
        return
    assert entry.taper_metadata is not None
    assert entry.taper_metadata.guidance_code
    assert entry.taper_metadata.guidance_text.strip()
    assert entry.taper_metadata.monitoring_text.strip()


@pytest.mark.parametrize(
    "entry",
    deprescribing_catalog_entries() or [pytest.param(None, marks=pytest.mark.skip(reason="catalog retired"))],
    ids=lambda entry: entry.rule.rule_id if entry is not None else "retired",
)
def test_catalog_source_and_version_fields_are_nonempty(entry: DeprescribingCatalogEntry):
    assert entry.source.strip()
    assert entry.version.strip()
    assert entry.evidence_id.strip()
    assert entry.reference_url.startswith("http")


def test_catalog_is_immutable_and_cached():
    first = deprescribing_catalog_entries()
    second = deprescribing_catalog_entries()
    assert first is second
    for entry in first:
        assert isinstance(entry, DeprescribingCatalogEntry)


def test_evidence_defaults_when_catalog_retired():
    defaults = deprescribing_evidence_defaults()
    assert defaults.source.strip()
    if deprescribing_rules():
        assert defaults.reference_url.startswith("http")
        assert defaults.citation.strip()
        assert defaults.last_reviewed.strip()


def test_deprescribing_rules_contain_no_patient_specific_fields():
    for rule in deprescribing_rules():
        field_names = {field.name for field in rule.__dataclass_fields__.values()}
        assert field_names.isdisjoint(PATIENT_SPECIFIC_RULE_FIELDS), rule.rule_id


@pytest.mark.parametrize("module_name", [
    "backend.services.knowledge.deprescribing_rules",
    "backend.services.knowledge.deprescribing_catalog",
])
def test_deprescribing_knowledge_respects_import_boundary(module_name: str):
    module = importlib.import_module(module_name)
    source = inspect.getsource(module)
    for marker in _FORBIDDEN_IMPORT_MARKERS:
        assert marker not in source, f"{module_name} must not import {marker}"


def test_deprescribing_knowledge_inventory_documents_legacy_split():
    rules_source = inspect.getsource(
        importlib.import_module("backend.services.knowledge.deprescribing_rules")
    )
    assert "Legacy parity inventory" in rules_source
    assert "deprescribing_catalog.py" in rules_source
    assert "deprescribing_synthesis.py" in rules_source
