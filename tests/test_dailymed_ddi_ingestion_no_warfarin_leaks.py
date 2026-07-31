"""Negative test — DDI ingestion must not embed proof-slice clinical values."""

from __future__ import annotations

from pathlib import Path

import pytest

INGESTION_ROOT = Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "ingestion"
DDI_MODULES = (
    INGESTION_ROOT / "ddi_section_selector.py",
    INGESTION_ROOT / "ddi_extractor.py",
    INGESTION_ROOT / "ddi_candidate_builder.py",
    INGESTION_ROOT / "dual_label_pipeline.py",
    Path(__file__).resolve().parents[1] / "backend" / "services" / "knowledge" / "dailymed_ddi_snapshot_pipeline.py",
)

FORBIDDEN_TOKENS = (
    "warfarin",
    "11289",
    "ibuprofen",
    "5640",
    "crit_warfarin_nsaid",
    "crit_warfarin_nsaid_bleeding",
    "curated_drug_interactions",
    "Avoid NSAIDs if possible",
)

FORBIDDEN_IMPORTS = (
    "interaction_parity",
    "crit_warfarin_nsaid_bleeding",
    "data/reference/",
    "catalog_importer",
    "curated_interactions",
)


@pytest.mark.parametrize("path", DDI_MODULES, ids=lambda p: p.name)
def test_ddi_modules_contain_no_proof_slice_clinical_values(path: Path):
    source = path.read_text(encoding="utf-8").lower()
    hits = [token for token in FORBIDDEN_TOKENS if token.lower() in source]
    assert hits == [], f"{path.name} contains forbidden proof-slice tokens: {hits}"


@pytest.mark.parametrize("path", DDI_MODULES, ids=lambda p: p.name)
def test_ddi_modules_do_not_import_legacy_catalog_sources(path: Path):
    source = path.read_text(encoding="utf-8")
    hits = [token for token in FORBIDDEN_IMPORTS if token in source]
    assert hits == [], f"{path.name} references forbidden legacy sources: {hits}"
