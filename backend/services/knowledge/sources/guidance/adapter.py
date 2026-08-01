"""CDC and FDA official guidance adapters built on the governed guideline pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.services.knowledge.ingestion.guideline_pipeline import ingest_guideline_document_candidates
from backend.services.knowledge.sources.models import CandidateRecommendation

QUALIFIER_PRESERVATION_HINTS = (
    "consider",
    "use caution",
    "when appropriate",
    "individualize",
    "weigh benefits and risks",
)


def ingest_official_guidance_document(
    *,
    corpus_path: Path,
    source_id: str,
    knowledge_snapshot_id: str,
    publisher: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[CandidateRecommendation]]:
    """Reuse governed guideline ingestion for CDC/FDA official documents."""
    _document, criteria, evidence = ingest_guideline_document_candidates(
        corpus_path=corpus_path,
        knowledge_snapshot_id=knowledge_snapshot_id,
        include_pair_candidates=True,
    )
    candidate_recommendations: list[CandidateRecommendation] = []
    for criterion in criteria:
        source_language = str(criterion.get("sourceLanguage") or "")
        qualifiers = [
            hint
            for hint in QUALIFIER_PRESERVATION_HINTS
            if hint in source_language.lower()
        ]
        candidate_recommendations.append(
            CandidateRecommendation(
                candidate_id=str(criterion.get("id") or ""),
                source_id=source_id,
                recommendation_identifier=str(
                    (criterion.get("sourceProvenance") or {}).get("sourceSection")
                    or criterion.get("id")
                    or ""
                ),
                population_expression=criterion.get("applicability") or {},
                trigger_expression=criterion.get("evaluatorDerivation") or {},
                supported_action_refs=[str(criterion.get("sourceAction") or "")],
                qualifiers=qualifiers,
                exceptions=[],
                evidence_refs=list(criterion.get("evidenceIds") or []),
                review_status="needs_review",
                active=False,
            )
        )
        criterion["family"] = "substance_related_risk"
        criterion["status"] = "candidate"
        criterion["lifecycleStatus"] = "candidate"
        criterion["review_status"] = "needs_review"
        criterion["active"] = False
        criterion["sourcePublisher"] = publisher
    return criteria, evidence, candidate_recommendations
