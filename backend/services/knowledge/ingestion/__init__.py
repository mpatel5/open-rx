"""Source-first knowledge ingestion pipelines (DailyMed, guidelines)."""

from backend.services.knowledge.ingestion.lab_threshold_extractor import (
    extract_lab_threshold_candidates_from_spl,
)
from backend.services.knowledge.ingestion.pipeline import ingest_medication_spl_candidates

__all__ = [
    "extract_lab_threshold_candidates_from_spl",
    "ingest_medication_spl_candidates",
]
