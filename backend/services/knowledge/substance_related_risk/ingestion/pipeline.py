"""Source ingestion lifecycle scaffolding for substance_related_risk knowledge."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

LifecycleStage = Literal[
    "source_ingestion",
    "extraction",
    "terminology_normalization",
    "candidate_criterion",
    "evidence_validation",
    "clinical_review",
    "generated_test_cases",
    "staging_snapshot",
    "parallel_evaluation",
    "approval",
    "activation",
]


@dataclass
class SubstanceRiskIngestionCandidate:
    source_document_id: str
    source_version: str
    source_passage: str
    source_section: str | None = None
    extraction_method: str | None = None
    candidate_criterion: dict[str, Any] = field(default_factory=dict)
    evidence_records: list[dict[str, Any]] = field(default_factory=list)
    entity_groups: list[dict[str, Any]] = field(default_factory=list)
    recommendations: list[dict[str, Any]] = field(default_factory=list)
    test_cases: list[dict[str, Any]] = field(default_factory=list)
    lifecycle_stage: LifecycleStage = "candidate_criterion"
    provenance: dict[str, Any] = field(default_factory=dict)

    def advance(self, stage: LifecycleStage) -> None:
        self.lifecycle_stage = stage


def build_candidate_from_source_extraction(
    *,
    source_document_id: str,
    source_version: str,
    source_passage: str,
    structured_payload: dict[str, Any],
) -> SubstanceRiskIngestionCandidate:
    """Preserve exact provenance while attaching structured extraction output."""
    return SubstanceRiskIngestionCandidate(
        source_document_id=source_document_id,
        source_version=source_version,
        source_passage=source_passage,
        source_section=structured_payload.get("source_section"),
        extraction_method=structured_payload.get("extraction_method"),
        candidate_criterion=dict(structured_payload.get("criterion") or {}),
        evidence_records=list(structured_payload.get("evidence_records") or []),
        entity_groups=list(structured_payload.get("entity_groups") or []),
        recommendations=list(structured_payload.get("recommendations") or []),
        test_cases=list(structured_payload.get("test_cases") or []),
        provenance={
            "source_document_id": source_document_id,
            "source_version": source_version,
            "source_passage": source_passage,
            "source_section": structured_payload.get("source_section"),
            "terminology_sources": structured_payload.get("terminology_sources") or [],
        },
    )
