"""Shared fixtures for Phase 1D AF guideline ingestion tests."""

from __future__ import annotations

from pathlib import Path

from backend.services.knowledge.ingestion.guideline_document import (
    default_af_guideline_corpus_path,
    load_governed_guideline_document,
)
from backend.services.knowledge.ingestion.guideline_section_selector import require_guideline_section

SNAPSHOT_ID = "snap_2026_08_guideline_af_v1"
VALIDATION_RECORD_ID = "val_phase1d_af_oral_anticoagulation"
SECTION_KEY = "4_2_1_oral_anticoagulation_for_stroke_prevention"


def af_corpus_path() -> Path:
    return default_af_guideline_corpus_path()


def governed_source_span() -> str:
    """Return the exact recommendation sentence from the governed corpus document."""
    document = load_governed_guideline_document(corpus_path=af_corpus_path())
    section_text = require_guideline_section(document, SECTION_KEY)
    start = section_text.index("For patients with atrial fibrillation")
    end = section_text.index("(Class I; Level of Evidence A).") + len("(Class I; Level of Evidence A).")
    return section_text[start:end]


def af_patient(*, sex: str, score: int | None):
    patient = {
        "age": 76,
        "sex": sex,
        "conditions": ["Atrial fibrillation (persistent)"],
    }
    risk_calculators = {}
    if score is not None:
        risk_calculators = {"cha2ds2_vasc": {"score": score}}
    return patient, risk_calculators
