"""Source-first knowledge ingestion pipelines (DailyMed, guidelines)."""

from backend.services.knowledge.ingestion.ci_pipeline import ingest_contraindication_spl_candidates
from backend.services.knowledge.ingestion.dual_label_pipeline import ingest_dual_label_ddi_candidates
from backend.services.knowledge.ingestion.lab_threshold_extractor import (
    extract_lab_threshold_candidates_from_spl,
)
from backend.services.knowledge.ingestion.pipeline import ingest_medication_spl_candidates

__all__ = [
    "extract_lab_threshold_candidates_from_spl",
    "ingest_contraindication_spl_candidates",
    "ingest_dual_label_ddi_candidates",
    "ingest_medication_spl_candidates",
]
