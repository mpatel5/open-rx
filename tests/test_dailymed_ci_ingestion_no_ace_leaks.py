"""Negative test — CI extractor must not embed drug-specific clinical rules."""

from __future__ import annotations

from pathlib import Path

import pytest

EXTRACTOR_MODULES = (
    Path(__file__).resolve().parents[1]
    / "backend"
    / "services"
    / "knowledge"
    / "ingestion"
    / "ci_extractor.py",
    Path(__file__).resolve().parents[1]
    / "backend"
    / "services"
    / "knowledge"
    / "ingestion"
    / "ci_pipeline.py",
)

FORBIDDEN_TOKENS = (
    "lisinopril",
    "ace inhibitor",
    "ace_inhibitor",
    "enalapril",
    "fetal",
    "discontinue",
    "crit_ace_inhibitor",
    "Avoid NSAIDs",
)

FORBIDDEN_IMPORTS = (
    "contraindication_parity",
    "crit_ace_inhibitor_pregnancy",
    "data/reference/",
    "catalog_importer",
    "critical_contraindication",
)


@pytest.mark.parametrize("path", EXTRACTOR_MODULES, ids=lambda p: p.name)
def test_ci_extractor_contains_no_drug_specific_clinical_rules(path: Path):
    source = path.read_text(encoding="utf-8").lower()
    hits = [token for token in FORBIDDEN_TOKENS if token.lower() in source]
    assert hits == [], f"{path.name} contains forbidden drug-specific tokens: {hits}"


@pytest.mark.parametrize("path", EXTRACTOR_MODULES, ids=lambda p: p.name)
def test_ci_extractor_does_not_import_legacy_catalog_sources(path: Path):
    source = path.read_text(encoding="utf-8")
    hits = [token for token in FORBIDDEN_IMPORTS if token in source]
    assert hits == [], f"{path.name} references forbidden legacy sources: {hits}"
