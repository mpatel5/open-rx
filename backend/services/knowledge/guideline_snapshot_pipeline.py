"""Orchestrate governed guideline ingestion into a production-eligible knowledge snapshot."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.services.knowledge.ingestion.guideline_document import assert_guideline_source_registered
from backend.services.knowledge.ingestion.guideline_pipeline import ingest_guideline_document_candidates
from backend.services.knowledge.ingestion.guideline_section_selector import require_guideline_section
from backend.services.knowledge.ingestion.validation import (
    promote_validated_criterion,
    validate_source_fidelity,
)
from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot


def build_guideline_source_snapshot(
    *,
    corpus_path: Path,
    snapshot_id: str,
    description: str,
    validation_record_id: str,
    clinical_reviewer: str = "automated_pipeline_promotion",
    section_keys: tuple[str, ...] | None = None,
    output_root: Path | None = None,
    mark_active: bool = False,
) -> Path:
    """
    Ingest governed guideline sections, validate source fidelity, promote, and write snapshot.

    Does not read deprescribing, geriatric, or optimizer JSON catalogs.
    """
    assert_guideline_source_registered()
    document, criteria, evidence = ingest_guideline_document_candidates(
        corpus_path=corpus_path,
        knowledge_snapshot_id=snapshot_id,
        section_keys=section_keys,
    )
    if not criteria:
        raise ValueError(f"No guideline criteria extracted from corpus at {corpus_path}.")

    promoted: list[dict[str, Any]] = []
    for criterion in criteria:
        section_key = (criterion.get("sourceProvenance") or {}).get("sourceSection", "")
        section_text = require_guideline_section(document, str(section_key))
        fidelity_ok, gaps = validate_source_fidelity(
            criterion=criterion,
            section_text=section_text,
        )
        if not fidelity_ok:
            raise ValueError(
                f"Source fidelity validation failed for {criterion.get('id')}: {gaps}"
            )
        promoted.append(
            promote_validated_criterion(
                criterion,
                validation_record_id=validation_record_id,
                clinical_reviewer=clinical_reviewer,
            )
        )

    return build_source_extracted_snapshot(
        snapshot_id=snapshot_id,
        criteria=promoted,
        evidence=evidence,
        description=description,
        output_root=output_root,
        mark_active=mark_active,
        source_label="Guideline source-extracted ingestion pipeline",
    )
