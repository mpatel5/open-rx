"""Negative test — ingestion pipeline must not embed proof-slice clinical values."""

from __future__ import annotations

from pathlib import Path

import pytest

INGESTION_ROOT = Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "ingestion"
PIPELINE_MODULES = (
    INGESTION_ROOT / "pipeline.py",
    INGESTION_ROOT / "spl_document.py",
    INGESTION_ROOT / "section_selector.py",
    INGESTION_ROOT / "lab_threshold_extractor.py",
    INGESTION_ROOT / "candidate_builder.py",
    INGESTION_ROOT / "validation.py",
    INGESTION_ROOT / "source_registry.py",
    INGESTION_ROOT / "versions.py",
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "dailymed_snapshot_pipeline.py",
)

FORBIDDEN_TOKENS = (
    "metformin",
    "6809",
    "crit_metformin",
    "egfr30",
    "crit_metformin_egfr30",
    "Avoid metformin when eGFR is below 30",
    "lactic acidosis",
)

FORBIDDEN_IMPORTS = (
    "renal_parity",
    "crit_metformin_egfr30",
    "data/reference/",
    "proof_slice",
    "catalog_importer",
    "knowledge.snapshot_builder",
)


@pytest.mark.parametrize("path", PIPELINE_MODULES, ids=lambda p: p.name)
def test_ingestion_modules_contain_no_proof_slice_clinical_values(path: Path):
    source = path.read_text(encoding="utf-8").lower()
    hits = [token for token in FORBIDDEN_TOKENS if token.lower() in source]
    assert hits == [], f"{path.name} contains forbidden proof-slice tokens: {hits}"


@pytest.mark.parametrize("path", PIPELINE_MODULES, ids=lambda p: p.name)
def test_ingestion_modules_do_not_import_legacy_clinical_sources(path: Path):
    source = path.read_text(encoding="utf-8")
    hits = [token for token in FORBIDDEN_IMPORTS if token in source]
    assert hits == [], f"{path.name} imports or references forbidden legacy sources: {hits}"


def test_lab_threshold_extractor_has_no_fixed_egfr_threshold_assignment():
    source = (INGESTION_ROOT / "lab_threshold_extractor.py").read_text(encoding="utf-8")
    forbidden_assignments = (
        "threshold_value = 30",
        "threshold = 30",
        '"value": 30',
    )
    hits = [item for item in forbidden_assignments if item in source]
    assert hits == []
