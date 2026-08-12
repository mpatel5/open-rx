"""Outcome label schema for future research — no heuristic OUD inference."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.windows import (
    SUPPORTED_OUTCOMES,
    PredictionHorizon,
)

LABEL_VERSION = "opioid_outcome_label_v1"


@dataclass(frozen=True)
class PredictionTarget:
    outcome: str
    horizon_days: int

    def __post_init__(self) -> None:
        if self.outcome not in SUPPORTED_OUTCOMES:
            raise ValueError(f"unsupported_outcome:{self.outcome}")
        if int(self.horizon_days) <= 0:
            raise ValueError("horizon_days_must_be_positive")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OpioidOutcomeLabel:
    patient_id: str | None
    prediction_date: str
    outcome: str
    horizon_days: int
    outcome_occurred: bool | None
    outcome_date: str | None
    label_source: str
    label_version: str = LABEL_VERSION
    validation_status: str = "research_proposal"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


FORBIDDEN_HEURISTIC_SOURCES = frozenset(
    {
        "inferred_from_opioid_prescription",
        "inferred_from_benzo_overlap",
        "inferred_from_prolonged_opioid_therapy",
        "inferred_from_trajectory_state",
        "inferred_from_mme",
    }
)


def create_outcome_label(
    *,
    patient_id: str | None,
    prediction_date: str,
    target: PredictionTarget | dict[str, Any],
    outcome_occurred: bool | None,
    outcome_date: str | None,
    label_source: str,
    label_version: str = LABEL_VERSION,
    validation_status: str = "research_proposal",
) -> OpioidOutcomeLabel:
    """Create a research label only from an explicit validated labeling definition.

    Refuses unsupported heuristics that would invent OUD/addiction labels.
    """
    if isinstance(target, dict):
        target = PredictionTarget(
            outcome=str(target["outcome"]),
            horizon_days=int(target["horizon_days"]),
        )
    source = str(label_source or "").strip()
    if not source:
        raise ValueError("label_source_required")
    if source in FORBIDDEN_HEURISTIC_SOURCES:
        raise ValueError(f"forbidden_heuristic_label_source:{source}")
    if outcome_occurred is True and not outcome_date:
        raise ValueError("outcome_date_required_when_occurred")
    return OpioidOutcomeLabel(
        patient_id=patient_id,
        prediction_date=prediction_date,
        outcome=target.outcome,
        horizon_days=target.horizon_days,
        outcome_occurred=outcome_occurred,
        outcome_date=outcome_date,
        label_source=source,
        label_version=label_version,
        validation_status=validation_status,
    )


def first_research_proposal_target() -> PredictionTarget:
    """Documented first experiment — not clinically validated."""
    return PredictionTarget(outcome="incident_oud", horizon_days=180)


def unlabeled_row_stub(
    *,
    patient_id: str | None,
    prediction_date: str,
    target: PredictionTarget,
) -> dict[str, Any]:
    """Feature rows may exist without labels; do not invent positives/negatives."""
    return {
        "patient_id": patient_id,
        "prediction_date": prediction_date,
        "outcome": target.outcome,
        "horizon_days": target.horizon_days,
        "outcome_occurred": None,
        "outcome_date": None,
        "label_source": None,
        "label_version": None,
        "labeled": False,
    }