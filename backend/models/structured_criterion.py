"""
Structured criteria — versioned knowledge-store unit of truth (Phase 1C).

Criteria are extracted from authoritative sources, validated, and promoted to
``active`` before they may produce patient-time findings.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from backend.models.clinical_contract import (
    ClinicalCode,
    CriterionLifecycleStatus,
    CriterionProvenanceClassification,
)

CriterionOperator = Literal["<", "<=", ">", ">=", "==", "in"]
ExpressionKind = Literal["comparison", "presence", "all", "any", "not"]


@dataclass
class CriterionExpression:
    kind: ExpressionKind
    factType: str | None = None
    code: str | None = None
    operator: CriterionOperator | None = None
    value: str | int | float | list[str | int | float] | None = None
    unit: str | None = None
    expected: bool | None = None
    expressions: list[CriterionExpression] = field(default_factory=list)
    expression: CriterionExpression | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"kind": self.kind}
        if self.factType is not None:
            payload["factType"] = self.factType
        if self.code is not None:
            payload["code"] = self.code
        if self.operator is not None:
            payload["operator"] = self.operator
        if self.value is not None:
            payload["value"] = self.value
        if self.unit is not None:
            payload["unit"] = self.unit
        if self.expected is not None:
            payload["expected"] = self.expected
        if self.expressions:
            payload["expressions"] = [item.to_dict() for item in self.expressions]
        if self.expression is not None:
            payload["expression"] = self.expression.to_dict()
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CriterionExpression:
        kind = data.get("kind")
        if kind in {"all", "any"}:
            return cls(
                kind=kind,
                expressions=[cls.from_dict(item) for item in data.get("expressions") or []],
            )
        if kind == "not":
            inner = data.get("expression")
            return cls(
                kind="not",
                expression=cls.from_dict(inner) if isinstance(inner, dict) else None,
            )
        return cls(
            kind=kind,
            factType=data.get("factType") or data.get("fact_type"),
            code=data.get("code"),
            operator=data.get("operator"),
            value=data.get("value"),
            unit=data.get("unit"),
            expected=data.get("expected"),
        )


@dataclass
class StructuredCriterion:
    id: str
    knowledgeSnapshotId: str
    subjectCodes: list[ClinicalCode]
    criterionType: str
    applicability: CriterionExpression
    sourceAction: str
    sourceLanguage: str
    evidenceIds: list[str]
    lifecycleStatus: CriterionLifecycleStatus
    validationMethod: str
    provenanceClassification: CriterionProvenanceClassification | None = None
    sourceAuthoritative: bool | None = None
    compatibilityBridge: bool | None = None
    sourceStrength: str | None = None
    extractionModelVersion: str | None = None
    objectCodes: list[ClinicalCode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "id": self.id,
            "knowledgeSnapshotId": self.knowledgeSnapshotId,
            "subjectCodes": [code.to_dict() for code in self.subjectCodes],
            "criterionType": self.criterionType,
            "applicability": self.applicability.to_dict(),
            "sourceAction": self.sourceAction,
            "sourceLanguage": self.sourceLanguage,
            "evidenceIds": self.evidenceIds,
            "lifecycleStatus": self.lifecycleStatus,
            "validationMethod": self.validationMethod,
        }
        if self.provenanceClassification is not None:
            payload["provenanceClassification"] = self.provenanceClassification
        if self.sourceAuthoritative is not None:
            payload["sourceAuthoritative"] = self.sourceAuthoritative
        if self.compatibilityBridge is not None:
            payload["compatibilityBridge"] = self.compatibilityBridge
        if self.objectCodes:
            payload["objectCodes"] = [code.to_dict() for code in self.objectCodes]
        if self.sourceStrength is not None:
            payload["sourceStrength"] = self.sourceStrength
        if self.extractionModelVersion is not None:
            payload["extractionModelVersion"] = self.extractionModelVersion
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StructuredCriterion:
        subject_codes = [
            ClinicalCode(
                system=item["system"],
                code=item["code"],
                display=item.get("display") or item["code"],
            )
            for item in data.get("subjectCodes") or []
        ]
        object_codes = [
            ClinicalCode(
                system=item["system"],
                code=item["code"],
                display=item.get("display") or item["code"],
            )
            for item in data.get("objectCodes") or []
        ]
        return cls(
            id=data["id"],
            knowledgeSnapshotId=data["knowledgeSnapshotId"],
            subjectCodes=subject_codes,
            objectCodes=object_codes,
            criterionType=data["criterionType"],
            applicability=CriterionExpression.from_dict(data["applicability"]),
            sourceAction=data["sourceAction"],
            sourceLanguage=data["sourceLanguage"],
            evidenceIds=list(data.get("evidenceIds") or []),
            lifecycleStatus=data["lifecycleStatus"],
            validationMethod=data.get("validationMethod") or "pending",
            provenanceClassification=data.get("provenanceClassification"),
            sourceAuthoritative=data.get("sourceAuthoritative"),
            compatibilityBridge=data.get("compatibilityBridge"),
            sourceStrength=data.get("sourceStrength"),
            extractionModelVersion=data.get("extractionModelVersion"),
        )
