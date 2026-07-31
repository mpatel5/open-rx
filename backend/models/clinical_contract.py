"""
Phase 1B canonical clinical contracts.

These types are the constitution's clinician-facing finding contract. The legacy
``Finding`` model (``backend.models.finding``) remains the internal engine
envelope until domain migration (Phases 1D–1F) retires it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ClinicalSourceType = Literal["dailymed_label", "guideline_rag", "medlineplus"]
PatientFactType = Literal[
    "medication",
    "lab",
    "diagnosis",
    "allergy",
    "symptom",
    "demographic",
]
ClinicalSeverity = Literal["high", "medium", "low"]
ProvenanceStatus = Literal["verified", "incomplete"]
SourceAgreement = Literal["consistent", "conflicting"]
RecommendationType = Literal[
    "review",
    "avoid",
    "discontinue_consideration",
    "dose_review",
    "monitor",
    "alternative_consideration",
    "informational",
]
CodeSystem = Literal[
    "rxnorm",
    "snomed_ct",
    "loinc",
    "icd_10_cm",
    "ucum",
    "internal",
]
CriterionLifecycleStatus = Literal[
    "extracted",
    "validation_pending",
    "validated",
    "rejected",
    "active",
    "superseded",
    "retired",
]
CriterionProvenanceClassification = Literal[
    "source_extracted",
    "legacy_migrated",
    "manually_authored_test_only",
]

SEVERITY_POLICY_VERSION = "governed_policy_snapshot"
RANKING_POLICY_VERSION = "governed_policy_snapshot"


@dataclass
class ClinicalCode:
    system: CodeSystem
    code: str
    display: str

    def to_dict(self) -> dict[str, Any]:
        return {"system": self.system, "code": self.code, "display": self.display}


@dataclass
class PatientFactReference:
    type: PatientFactType
    id: str
    displayName: str
    code: ClinicalCode | None = None
    observedValue: str | None = None
    observedAt: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "id": self.id,
            "displayName": self.displayName,
        }
        if self.code is not None:
            payload["code"] = self.code.to_dict()
        if self.observedValue is not None:
            payload["observedValue"] = self.observedValue
        if self.observedAt is not None:
            payload["observedAt"] = self.observedAt
        return payload


@dataclass
class ClinicalEvidence:
    id: str
    sourceType: ClinicalSourceType
    sourceTitle: str
    excerpt: str
    organization: str | None = None
    sectionTitle: str | None = None
    sourceId: str | None = None
    contentHash: str | None = None
    knowledgeSnapshotId: str | None = None
    documentVersion: str | None = None
    retrievedAt: str | None = None
    chunkId: str | None = None
    labelSetId: str | None = None
    labelVersion: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        return {key: value for key, value in payload.items() if value is not None}


@dataclass
class ClinicalRecommendation:
    id: str
    sourceAction: str
    patientApplication: str
    clinicianPrompt: str
    supportingEvidenceIds: list[str]
    triggeringPatientFactIds: list[str]
    recommendationType: RecommendationType

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ClinicalFinding:
    id: str
    analysisId: str
    rank: int
    severity: ClinicalSeverity
    category: str
    title: str
    summary: str
    reason: str
    recommendation: ClinicalRecommendation
    patientFacts: list[PatientFactReference]
    evidence: list[ClinicalEvidence]
    provenanceStatus: ProvenanceStatus
    sourceAgreement: SourceAgreement
    conflictNote: str | None = None
    structuredCriterionId: str | None = None
    primaryEvidence: list[dict[str, Any]] | None = None
    supportingGuidelines: list[dict[str, Any]] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "analysisId": self.analysisId,
            "rank": self.rank,
            "severity": self.severity,
            "category": self.category,
            "title": self.title,
            "summary": self.summary,
            "reason": self.reason,
            "recommendation": self.recommendation.to_dict(),
            "patientFacts": [fact.to_dict() for fact in self.patientFacts],
            "evidence": [item.to_dict() for item in self.evidence],
            "provenanceStatus": self.provenanceStatus,
            "sourceAgreement": self.sourceAgreement,
        }
        if self.conflictNote is not None:
            payload["conflictNote"] = self.conflictNote
        if self.structuredCriterionId is not None:
            payload["structuredCriterionId"] = self.structuredCriterionId
        if getattr(self, "primaryEvidence", None):
            payload["primaryEvidence"] = self.primaryEvidence
        if getattr(self, "supportingGuidelines", None):
            payload["supportingGuidelines"] = self.supportingGuidelines
        return payload


@dataclass
class AnalysisVersion:
    analysisId: str
    engineBuildId: str
    engineCommitHash: str
    knowledgeSnapshotId: str
    knowledgeSnapshotHash: str
    rankingPolicyVersion: str
    severityPolicyVersion: str
    guidelineSnapshotIds: list[str]
    dailyMedSnapshotId: str
    generatedAt: str
    medlinePlusSnapshotId: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        return {key: value for key, value in payload.items() if value is not None}


@dataclass
class EvidenceGateReport:
    """Observability output for report-only or enforce mode."""

    mode: Literal["report_only", "enforce"]
    total_candidates: int
    would_pass: int
    would_suppress: int
    suppressed_findings: list[dict[str, Any]] = field(default_factory=list)
    suppression_reasons: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
