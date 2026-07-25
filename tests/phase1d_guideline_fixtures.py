"""Shared fixtures for Phase 1D AF guideline ingestion tests."""

from __future__ import annotations

from pathlib import Path

from backend.services.knowledge.ingestion.guideline_document import default_af_guideline_corpus_path

SNAPSHOT_ID = "snap_2026_08_guideline_af_v1"
VALIDATION_RECORD_ID = "val_phase1d_af_oral_anticoagulation"
SECTION_KEY = "4_2_1_oral_anticoagulation_for_stroke_prevention"
EXPECTED_SOURCE_SPAN = (
    "For patients with atrial fibrillation and a CHA2DS2-VASc score of 2 or greater in men, "
    "or 3 or greater in women, oral anticoagulation with a vitamin K antagonist or a "
    "direct-acting oral anticoagulant (direct factor Xa inhibitor or direct thrombin inhibitor) "
    "is recommended to reduce the risk of stroke and systemic thromboembolism "
    "(Class I; Level of Evidence A)."
)


def af_corpus_path() -> Path:
    return default_af_guideline_corpus_path()
