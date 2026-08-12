"""Data models for Opioid Safety Trajectory."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


TRAJECTORY_STATES = (
    "insufficient_data",
    "stable",
    "emerging_concern",
    "increasing_risk",
    "high_concern",
)

TRAJECTORY_DIRECTIONS = (
    "improving",
    "stable",
    "worsening",
    "insufficient_history",
)

RULE_VERSION = "opioid_safety_trajectory_v1"
FEATURE_VERSION = "opioid_trajectory_features_v1"


@dataclass
class OpioidObservation:
    """One dated clinical observation contributing to longitudinal history."""

    observation_date: str | None = None
    medications: list[dict[str, Any]] = field(default_factory=list)
    opioid_medications: list[dict[str, Any]] = field(default_factory=list)
    benzodiazepine_medications: list[dict[str, Any]] = field(default_factory=list)
    other_cns_depressant_medications: list[dict[str, Any]] = field(default_factory=list)
    pain_score: float | None = None
    pain_scale: str | None = None
    pain_diagnosis: str | None = None
    pain_location: str | None = None
    pain_duration: str | None = None
    functional_status: str | None = None
    functional_score: float | None = None
    functional_scale: str | None = None
    functional_goal: str | None = None
    functional_goal_status: str | None = None  # achieved | partially_achieved | not_achieved | unknown
    treatment_response: str | None = None
    treatment_benefit_status: str | None = None
    patient_reported_improvement: bool | None = None
    diagnoses: list[str] = field(default_factory=list)
    prior_overdose: bool | None = None
    prior_opioid_adverse_event: bool | None = None
    prior_oud: bool | None = None
    substance_use_history_status: str | None = None  # known_present | known_absent | unknown
    taps_status: str | None = None
    taps_result: dict[str, Any] | None = None
    naloxone_status: str | None = None
    specialist_involvement: list[str] = field(default_factory=list)
    non_opioid_therapy: list[str] = field(default_factory=list)
    non_opioid_medications: list[str] = field(default_factory=list)
    physical_therapy: bool | None = None
    procedures: list[str] = field(default_factory=list)
    imaging_labs: list[str] | dict[str, Any] | None = None
    source: str | None = None
    opioid_dose: str | None = None
    opioid_frequency: str | None = None
    prescription_date: str | None = None
    refill_date: str | None = None
    prescriber: str | None = None
    pharmacy: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OpioidTrajectoryFeatures:
    patient_id: str | None
    as_of_date: str | None
    opioid_active: bool | None = None
    observation_count: int = 0
    dated_observation_count: int = 0

    opioid_days_30d: int | None = None
    opioid_days_90d: int | None = None
    opioid_days_180d: int | None = None
    continuous_opioid_days: int | None = None

    opioid_prescription_count_30d: int | None = None
    opioid_prescription_count_90d: int | None = None
    opioid_prescription_count_180d: int | None = None

    opioid_prescriber_count_90d: int | None = None
    opioid_prescriber_count_180d: int | None = None
    pharmacy_count_90d: int | None = None
    pharmacy_count_180d: int | None = None

    current_mme: float | None = None
    average_mme_30d: float | None = None
    average_mme_90d: float | None = None
    peak_mme_90d: float | None = None
    mme_change_30d: float | None = None
    mme_change_90d: float | None = None
    mme_status: str = "unavailable"

    benzodiazepine_overlap_days_30d: int | None = None
    benzodiazepine_overlap_days_90d: int | None = None
    benzodiazepine_overlap_active: bool | None = None
    other_cns_depressant_overlap: bool | None = None

    pain_score_current: float | None = None
    pain_score_previous: float | None = None
    pain_score_change: float | None = None
    pain_trend: str | None = None
    functional_status_current: str | None = None
    functional_status_previous: str | None = None
    functional_trend: str | None = None
    functional_improvement: bool | None = None
    functional_goal: str | None = None
    functional_goal_status: str | None = None
    treatment_benefit_status: str | None = None
    opioid_exposure_direction: str | None = None
    pain_function: dict[str, Any] = field(default_factory=dict)

    prior_overdose: bool | None = None
    prior_opioid_adverse_event: bool | None = None
    prior_oud: bool | None = None
    substance_use_history_status: str | None = None
    taps_status: str | None = None
    taps_result: dict[str, Any] | None = None
    naloxone_consideration: bool | None = None

    pain_diagnosis: str | None = None
    pain_duration: str | None = None

    current_opioid_medications: list[str] = field(default_factory=list)
    current_benzodiazepine_medications: list[str] = field(default_factory=list)

    data_completeness: str = "insufficient"  # sufficient | partial | insufficient
    missing: list[str] = field(default_factory=list)
    feature_version: str = FEATURE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TrajectoryFactor:
    factor_id: str
    status: str  # active | inactive | unknown
    change: str  # new | worsening | improving | resolved | unchanged | unknown
    label: str
    clinical_role: str  # governed_escalator | observational_only
    medications: list[str] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TrajectoryAssessment:
    assessment_id: str
    patient_id: str | None
    assessment_date: str
    trajectory: str
    direction: str
    contributing_factors: list[TrajectoryFactor] = field(default_factory=list)
    data_completeness: str = "insufficient"
    missing: list[str] = field(default_factory=list)
    clinical_considerations: list[dict[str, Any]] = field(default_factory=list)
    persistent_pain_panel: dict[str, Any] = field(default_factory=dict)
    patient_presentation: dict[str, Any] = field(default_factory=dict)
    features: dict[str, Any] = field(default_factory=dict)
    evidence_version: str | None = None
    rule_version: str = RULE_VERSION
    model_version: str | None = None
    predictor_status: str = "disabled"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["contributing_factors"] = [factor.to_dict() for factor in self.contributing_factors]
        return payload
