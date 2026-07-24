"""Negative test — CI ingestion must not embed proof-slice clinical values."""

from __future__ import annotations

from pathlib import Path

import pytest

INGESTION_ROOT = Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "ingestion"
CI_MODULES = (
    INGESTION_ROOT / "ci_section_selector.py",
    INGESTION_ROOT / "ci_extractor.py",
    INGESTION_ROOT / "ci_candidate_builder.py",
    INGESTION_ROOT / "ci_pipeline.py",
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "dailymed_ci_snapshot_pipeline.py",
)

FORBIDDEN_TOKENS = (
    "lisinopril",
    "29046",
    "crit_ace_inhibitor",
    "crit_ace_inhibitor_pregnancy",
    "Discontinue ACE inhibitor",
    "fetal renal injury",
    "contraindication_critical",
)

FORBIDDEN_IMPORTS = (
    "contraindication_parity",
    "crit_ace_inhibitor_pregnancy",
    "data/reference/",
    "catalog_importer",
    "critical_contraindication",
)


@pytest.mark.parametrize("path", CI_MODULES, ids=lambda p: p.name)
def test_ci_modules_contain_no_proof_slice_clinical_values(path: Path):
    source = path.read_text(encoding="utf-8").lower()
    hits = [token for token in FORBIDDEN_TOKENS if token.lower() in source]
    assert hits == [], f"{path.name} contains forbidden proof-slice tokens: {hits}"


@pytest.mark.parametrize("path", CI_MODULES, ids=lambda p: p.name)
def test_ci_modules_do_not_import_legacy_catalog_sources(path: Path):
    source = path.read_text(encoding="utf-8")
    hits = [token for token in FORBIDDEN_IMPORTS if token in source]
    assert hits == [], f"{path.name} references forbidden legacy sources: {hits}"
