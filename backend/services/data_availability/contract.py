"""Shared assessment contract for the Data Availability Layer.

Clinical engines return an :class:`AssessmentStatus` to say *whether* they were
able to evaluate a question — separating "assessed, no problem found" from
"could not assess because required data is missing".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Availability(str, Enum):
    ASSESSED = "assessed"
    UNABLE_TO_ASSESS = "unable_to_assess"
    NOT_APPLICABLE = "not_applicable"


@dataclass
class AssessmentStatus:
    """Whether an engine could evaluate something, and why not if it couldn't."""

    status: Availability
    reason: str | None = None
    recommendation: str | None = None
    confidence: str = "high"
    missing_inputs: list[str] = field(default_factory=list)

    @classmethod
    def assessed(cls, *, confidence: str = "high") -> "AssessmentStatus":
        return cls(status=Availability.ASSESSED, confidence=confidence)

    @classmethod
    def unable(
        cls,
        *,
        reason: str,
        recommendation: str | None = None,
        missing_inputs: list[str] | None = None,
        confidence: str = "low",
    ) -> "AssessmentStatus":
        return cls(
            status=Availability.UNABLE_TO_ASSESS,
            reason=reason,
            recommendation=recommendation,
            confidence=confidence,
            missing_inputs=list(missing_inputs or []),
        )

    @classmethod
    def not_applicable(cls, *, reason: str | None = None) -> "AssessmentStatus":
        return cls(status=Availability.NOT_APPLICABLE, reason=reason, confidence="high")

    @property
    def is_assessable(self) -> bool:
        return self.status is Availability.ASSESSED

    @property
    def is_unable(self) -> bool:
        return self.status is Availability.UNABLE_TO_ASSESS

    @property
    def is_applicable(self) -> bool:
        return self.status is not Availability.NOT_APPLICABLE

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "reason": self.reason,
            "recommendation": self.recommendation,
            "confidence": self.confidence,
            "missing_inputs": list(self.missing_inputs),
        }
