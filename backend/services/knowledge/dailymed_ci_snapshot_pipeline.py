"""Orchestrate DailyMed contraindication ingestion into a production snapshot."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.services.knowledge.ingestion.ci_pipeline import ingest_contraindication_spl_candidates
from backend.services.knowledge.ingestion.validation import (
    promote_validated_criterion,
    validate_source_fidelity,
)
from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot


def build_dailymed_ci_snapshot(
    *,
    ingredient_name: str,
    subject_codes: list[dict[str, str]],
    condition_id: str,
    condition_match_tokens: list[str],
    applicability: dict[str, Any],
    snapshot_id: str,
    description: str,
    validation_record_id: str,
    trigger_id: str | None = None,
    clinical_reviewer: str = "automated_pipeline_promotion",
    search_fn: Callable | None = None,
    document_fetcher: Callable | None = None,
    output_root: Path | None = None,
    mark_active: bool = False,
) -> Path:
    """
    Ingest SPL contraindication sections, validate, promote, and write snapshot.

    Does not read legacy JSON clinical catalogs or proof-slice criterion files.
    """
    document, criteria, evidence = ingest_contraindication_spl_candidates(
        ingredient_name=ingredient_name,
        subject_codes=subject_codes,
        condition_id=condition_id,
        condition_match_tokens=condition_match_tokens,
        applicability=applicability,
        knowledge_snapshot_id=snapshot_id,
        trigger_id=trigger_id,
        search_fn=search_fn,
        document_fetcher=document_fetcher,
    )
    if not criteria:
        raise ValueError(
            f"No contraindication criteria extracted for ingredient {ingredient_name!r}."
        )

    promoted: list[dict[str, Any]] = []
    for criterion in criteria:
        section_key = (criterion.get("sourceProvenance") or {}).get("sourceSection", "")
        section_text = document.section_text(str(section_key))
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
