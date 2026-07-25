"""Shared fixtures for AF anticoagulant-NSAID guideline pair slice tests."""

from __future__ import annotations

from pathlib import Path

from backend.services.knowledge.ingestion.guideline_document import (
    default_af_guideline_corpus_path,
    load_governed_guideline_document,
)
from backend.services.knowledge.ingestion.guideline_section_selector import require_guideline_section

SNAPSHOT_ID = "snap_2026_08_guideline_af_bleeding_risk_v1"
VALIDATION_RECORD_ID = "val_phase1e_af_bleeding_risk_nsaid"
SECTION_KEY = "6_1_2_bleeding_risk_factor_evaluation"
DAILYMED_CRITERION_ID = "crit_src_drug_interactions_ddi_11289_5640_fixture-"
DAILYMED_SNAPSHOT_ID = "snap_2026_08_dailymed_combined_v1"
REVIEW_ID = "review_af_bleeding_risk_nsaid_2026_07_24"


def af_corpus_path() -> Path:
    return default_af_guideline_corpus_path()


def governed_primary_source_span() -> str:
    document = load_governed_guideline_document(corpus_path=af_corpus_path())
    section_text = require_guideline_section(document, SECTION_KEY)
    start = section_text.index("Patients with AF should be evaluated")
    end = section_text.index("(Class I; Level of Evidence B-NR).") + len(
        "(Class I; Level of Evidence B-NR)."
    )
    return section_text[start:end]


def af_patient(*, conditions: list[str] | None = None) -> dict:
    return {
        "age": 76,
        "sex": "male",
        "conditions": conditions or ["Atrial fibrillation (persistent)"],
    }
