"""Shared governed source and evidence models for substance-related knowledge."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ReviewStatus = Literal[
    "needs_review",
    "in_review",
    "approved",
    "rejected",
]

LifecycleStatus = Literal[
    "candidate",
    "technically_validated",
    "active",
    "retired",
]


def _drop_none(payload: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if value is not None}


@dataclass
class SourceGovernanceMetadata:
    publisher: str | None = None
    official_source_url: str | None = None
    document_identifier: str | None = None
    document_version: str | None = None
    publication_date: str | None = None
    effective_date: str | None = None
    retrieved_at: str | None = None
    content_hash: str | None = None
    source_hash: str | None = None
    media_type: str | None = None
    local_artifact_path: str | None = None
    license_status: str = "pending_review"
    public_domain_status: str | None = None
    attribution_requirements: list[str] = field(default_factory=list)
    attribution_required: bool = False
    modification_policy: str | None = None
    redistribution_policy: str | None = None
    commercial_use_policy: str | None = None
    third_party_content_status: str | None = None
    review_status: ReviewStatus = "needs_review"

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(asdict(self))


@dataclass
class SourceArtifact:
    source_id: str
    source_type: str
    official_source_url: str
    publisher: str
    document_identifier: str
    document_version: str
    retrieved_at: str
    content_hash: str
    media_type: str
    local_artifact_path: str
    license_metadata: dict[str, Any] = field(default_factory=dict)
    publication_date: str | None = None
    effective_date: str | None = None
    license_status: str | None = None
    attribution_requirements: list[str] = field(default_factory=list)
    review_status: ReviewStatus = "needs_review"

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(asdict(self))


@dataclass
class SourceDocument:
    source_id: str
    source_type: str
    title: str
    official_source_url: str
    publisher: str
    document_identifier: str
    document_version: str
    artifacts: list[SourceArtifact] = field(default_factory=list)
    related_source_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["artifacts"] = [artifact.to_dict() for artifact in self.artifacts]
        return payload


@dataclass
class EvidenceRecord:
    evidence_id: str
    source_id: str
    source_version: str
    exact_source_passage: str
    content_hash: str
    review_status: ReviewStatus
    section_name: str | None = None
    section_identifier: str | None = None
    page_number: int | None = None
    normalized_concepts: list[dict[str, Any]] = field(default_factory=list)
    source_type: str | None = None
    source_title: str | None = None
    canonical_url: str | None = None
    related_dailymed_source_id: str | None = None
    official_source_url: str | None = None
    recommendation_identifier: str | None = None
    population: str | None = None
    qualifiers: list[str] = field(default_factory=list)
    exceptions: list[str] = field(default_factory=list)
    evidence_strength: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return _drop_none(asdict(self))


@dataclass
class CandidateCriterion:
    criterion_id: str
    family: str
    source_id: str
    evidence_refs: list[str]
    status: LifecycleStatus = "candidate"
    review_status: ReviewStatus = "needs_review"
    active: bool = False
    trigger_expression: dict[str, Any] = field(default_factory=dict)
    applicability: dict[str, Any] = field(default_factory=dict)
    outcomes: list[dict[str, Any]] = field(default_factory=list)
    priority: dict[str, Any] = field(default_factory=dict)
    recommendation_refs: list[str] = field(default_factory=list)
    presentation: dict[str, Any] = field(default_factory=dict)
    source_provenance: dict[str, Any] = field(default_factory=dict)
    corroborating_source_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CandidateRecommendation:
    candidate_id: str
    source_id: str
    recommendation_identifier: str
    evidence_refs: list[str]
    review_status: ReviewStatus = "needs_review"
    active: bool = False
    population_expression: dict[str, Any] = field(default_factory=dict)
    trigger_expression: dict[str, Any] = field(default_factory=dict)
    supported_action_refs: list[str] = field(default_factory=list)
    qualifiers: list[str] = field(default_factory=list)
    exceptions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SafetySignal:
    signal_id: str
    source_type: str
    report_count: int
    serious_report_count: int
    status: str = "research_only"
    eligible_for_runtime_detection: bool = False
    primary_exposure_refs: list[str] = field(default_factory=list)
    co_exposure_refs: list[str] = field(default_factory=list)
    reaction_concept_refs: list[str] = field(default_factory=list)
    date_range: dict[str, str | None] = field(default_factory=dict)
    query_definition: dict[str, Any] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScreeningInstrument:
    instrument_id: str
    version: str
    title: str
    source_refs: list[str]
    review_status: ReviewStatus = "needs_review"
    active: bool = False
    license_status: str = "pending_review"
    clinical_validation_status: str | None = None
    implementation_status: str | None = None
    content_status: str | None = None
    population_expression: dict[str, Any] = field(default_factory=dict)
    questions: list[dict[str, Any]] = field(default_factory=list)
    branching_rules: list[dict[str, Any]] = field(default_factory=list)
    scoring_rules: dict[str, Any] = field(default_factory=dict)
    interpretation_rules: list[dict[str, Any]] = field(default_factory=list)
    emits_diagnosis: bool = False
    publisher: str | None = None
    official_source_url: str | None = None
    publication_date: str | None = None
    source_hash: str | None = None
    attribution_requirements: list[str] = field(default_factory=list)
    attribution_required: bool = False
    modification_policy: str | None = None
    redistribution_policy: str | None = None
    commercial_use_policy: str | None = None
    public_domain_status: str | None = None
    presentation: dict[str, Any] = field(default_factory=dict)
    stages: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class InterventionPathway:
    pathway_id: str
    version: str
    source_refs: list[str]
    review_status: ReviewStatus = "needs_review"
    active: bool = False
    entry_conditions: dict[str, Any] = field(default_factory=dict)
    steps: list[dict[str, Any]] = field(default_factory=list)
    title: str | None = None
    publisher: str | None = None
    official_source_url: str | None = None
    publication_date: str | None = None
    license_status: str = "pending_review"
    source_hash: str | None = None
    attribution_requirements: list[str] = field(default_factory=list)
    third_party_content_status: str | None = None
    modification_policy: str | None = None
    redistribution_policy: str | None = None
    public_domain_status: str | None = None
    source_provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SourceSnapshot:
    snapshot_id: str
    active: bool
    manifest: dict[str, Any]
    source_artifacts: list[SourceArtifact] = field(default_factory=list)
    evidence_records: list[EvidenceRecord] = field(default_factory=list)
    candidate_criteria: list[CandidateCriterion] = field(default_factory=list)
    candidate_recommendations: list[CandidateRecommendation] = field(default_factory=list)
    safety_signals: list[SafetySignal] = field(default_factory=list)
    screening_instruments: list[ScreeningInstrument] = field(default_factory=list)
    intervention_pathways: list[InterventionPathway] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "active": self.active,
            "manifest": self.manifest,
            "source_artifacts": [item.to_dict() for item in self.source_artifacts],
            "evidence_records": [item.to_dict() for item in self.evidence_records],
            "candidate_criteria": [item.to_dict() for item in self.candidate_criteria],
            "candidate_recommendations": [item.to_dict() for item in self.candidate_recommendations],
            "safety_signals": [item.to_dict() for item in self.safety_signals],
            "screening_instruments": [item.to_dict() for item in self.screening_instruments],
            "intervention_pathways": [item.to_dict() for item in self.intervention_pathways],
        }
