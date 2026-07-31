"""Orchestrate dual-label DailyMed DDI ingestion into a production snapshot."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.services.knowledge.ingestion.dual_label_pipeline import ingest_dual_label_ddi_candidates
from backend.services.knowledge.ingestion.validation import (
    promote_validated_criterion,
    validate_source_fidelity,
)
from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot


def build_dailymed_ddi_snapshot(
    *,
    subject_ingredient: str,
    subject_codes: list[dict[str, str]],
    object_ingredient: str,
    object_codes: list[dict[str, str]],
    subject_interactant_tokens: list[str],
    object_interactant_tokens: list[str],
    snapshot_id: str,
    description: str,
    validation_record_id: str,
    clinical_reviewer: str = "automated_pipeline_promotion",
    subject_search_fn: Callable | None = None,
    subject_document_fetcher: Callable | None = None,
    object_search_fn: Callable | None = None,
    object_document_fetcher: Callable | None = None,
    output_root: Path | None = None,
    mark_active: bool = False,
) -> Path:
    """
    Ingest dual-label SPL sections, validate source fidelity, promote, and write snapshot.

    Does not read curated interaction-pair catalogs or proof-slice criteria.
    """
    subject_document, object_document, criteria, evidence = ingest_dual_label_ddi_candidates(
        subject_ingredient=subject_ingredient,
        subject_codes=subject_codes,
        object_ingredient=object_ingredient,
        object_codes=object_codes,
        subject_interactant_tokens=subject_interactant_tokens,
        object_interactant_tokens=object_interactant_tokens,
        knowledge_snapshot_id=snapshot_id,
        subject_search_fn=subject_search_fn,
        subject_document_fetcher=subject_document_fetcher,
        object_search_fn=object_search_fn,
        object_document_fetcher=object_document_fetcher,
    )
    if not criteria:
        raise ValueError(
            f"No DDI criteria extracted for {subject_ingredient!r} + {object_ingredient!r}."
        )

    promoted: list[dict[str, Any]] = []
    for criterion in criteria:
        provenance = criterion.get("sourceProvenance") or {}
        section_key = str(provenance.get("sourceSection") or "")
        label_role = provenance.get("labelRole")
        document = subject_document if label_role == "subject" else object_document
        section_text = document.section_text(section_key)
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
    )
