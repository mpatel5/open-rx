"""
Reviewable guideline criterion candidate artifacts (Phase 3.1b).

Candidates are proposed clinical knowledge extracted from governed guideline
sections. They are **not** executable until separately promoted into an approved
knowledge snapshot.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from backend.models.guideline_criterion import GuidelineReviewStatus

GuidelineCandidateReviewStatus = Literal["candidate", "reviewed", "rejected"]
EXTRACTION_REVIEW_STATUSES = frozenset({"candidate", "reviewed", "rejected"})
PROMOTION_ONLY_REVIEW_STATUSES = frozenset({"approved", "superseded"})

UNPROMOTED_SNAPSHOT_ID = "candidate_unpromoted"


@dataclass
class GuidelineCriterionCandidate:
    candidate_id: str
    guideline_id: str
    guideline_version: str
    source_section: str
    source_pages: list[int]
    source_excerpt: str
    condition: str | None
    route_id: str | None
    eligibility: dict[str, Any]
    exclusions: dict[str, Any] | None
    recommended_action: str
    recommendation_class: str | None
    evidence_level: str | None
    proposed_gap_interpretation: dict[str, Any]
    extraction_method: str
    extraction_model_version: str
    extraction_confidence: str
    review_status: GuidelineCandidateReviewStatus
    validation_results: dict[str, Any]
    source_provenance: dict[str, Any]
    source_quote_hash: str
    document_hash: str
    drafted_criterion: dict[str, Any]
    contract_profile: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GuidelineCriterionCandidate:
        return cls(**data)


def build_candidate_id(
    *,
    section_key: str,
    guideline_id: str,
    source_span_normalized: str,
) -> str:
    section_token = re.sub(r"[^a-z0-9]+", "_", section_key.lower()).strip("_")
    doc_token = guideline_id.replace("-", "_")
    span_hash = hashlib.sha256(source_span_normalized.encode("utf-8")).hexdigest()[:8]
    return f"cand_{section_token}_{doc_token}_{span_hash}"


def source_quote_hash(source_span_normalized: str) -> str:
    return hashlib.sha256(source_span_normalized.encode("utf-8")).hexdigest()


def assert_extraction_review_status(status: str) -> None:
    if status in PROMOTION_ONLY_REVIEW_STATUSES:
        raise ValueError(f"review_status_reserved_for_promotion:{status}")
    if status not in EXTRACTION_REVIEW_STATUSES:
        raise ValueError(f"invalid_extraction_review_status:{status}")


def transition_candidate_review_status(
    candidate: GuidelineCriterionCandidate,
    new_status: GuidelineCandidateReviewStatus,
) -> GuidelineCriterionCandidate:
    assert_extraction_review_status(new_status)
    payload = candidate.to_dict()
    payload["review_status"] = new_status
    payload["updated_at"] = datetime.now(UTC).isoformat()
    return GuidelineCriterionCandidate.from_dict(payload)
