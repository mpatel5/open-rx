"""Versioned ML/research feature snapshots (schema V1).

Clinical runtime features and ML snapshots are related but intentionally separate.
Do not fabricate unavailable fields. Do not use future information.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.feature_builder import (
    build_opioid_trajectory_features,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.windows import (
    DEFAULT_OBSERVATION_WINDOW_DAYS,
    ObservationWindow,
    assert_no_future_leakage,
    build_observation_window,
    filter_observations_for_prediction,
)

OPIOID_ML_FEATURE_VERSION = "opioid_ml_features_v1"


@dataclass
class OpioidMLFeatureSnapshotV1:
    """Flat research feature row — fields unavailable today remain null."""

    patient_id: str | None
    prediction_date: str
    observation_start: str
    observation_end: str
    observation_window_days: int

    opioid_active: bool | None = None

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

    prior_overdose: bool | None = None
    prior_opioid_adverse_event: bool | None = None
    prior_oud: bool | None = None

    taps_status: str | None = None
    taps_result: dict[str, Any] | None = None

    pain_score_current: float | None = None
    pain_score_change: float | None = None
    functional_status: str | None = None
    functional_improvement: bool | None = None

    naloxone_consideration: bool | None = None

    data_completeness: str | None = None
    missing: list[str] = field(default_factory=list)

    feature_version: str = OPIOID_ML_FEATURE_VERSION
    clinical_feature_version: str | None = None
    leakage_filter_applied: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_ml_feature_snapshot_v1(
    *,
    patient_id: str | None,
    prediction_date: str,
    observations: list[dict[str, Any]] | None = None,
    current_medications: list[dict[str, Any]] | None = None,
    opioid_active_hint: bool | None = None,
    benzo_active_hint: bool | None = None,
    naloxone_consideration: bool | None = None,
    taps_status: str | None = None,
    taps_result: dict[str, Any] | None = None,
    observation_window_days: int = DEFAULT_OBSERVATION_WINDOW_DAYS,
    observation_start: str | None = None,
    future_events: list[dict[str, Any]] | None = None,
) -> OpioidMLFeatureSnapshotV1:
    """Build V1 ML features using only information on/before prediction_date."""
    window = build_observation_window(
        prediction_date,
        observation_window_days=observation_window_days,
        observation_start=observation_start,
    )
    safe_observations = filter_observations_for_prediction(
        observations,
        prediction_date=window.prediction_date,
        observation_start=window.observation_start,
    )
    assert_no_future_leakage(safe_observations, prediction_date=window.prediction_date)
    if future_events:
        # Explicit guard for callers that pass mixed event streams.
        assert_no_future_leakage(
            filter_observations_for_prediction(
                future_events,
                prediction_date=window.prediction_date,
                observation_start=window.observation_start,
            ),
            prediction_date=window.prediction_date,
        )

    clinical = build_opioid_trajectory_features(
        patient_id=patient_id,
        as_of_date=window.prediction_date,
        observations=safe_observations,
        current_medications=current_medications,
        opioid_active_hint=opioid_active_hint,
        benzo_active_hint=benzo_active_hint,
        naloxone_consideration=naloxone_consideration,
        taps_status=taps_status,
        taps_result=taps_result,
    )
    clinical_dict = clinical.to_dict()

    return OpioidMLFeatureSnapshotV1(
        patient_id=patient_id,
        prediction_date=window.prediction_date,
        observation_start=window.observation_start,
        observation_end=window.observation_end,
        observation_window_days=window.observation_window_days,
        opioid_active=clinical_dict.get("opioid_active"),
        # Day/count/MME fields stay null until structured fill/MME data exists.
        opioid_days_30d=None,
        opioid_days_90d=None,
        opioid_days_180d=None,
        continuous_opioid_days=None,
        opioid_prescription_count_30d=None,
        opioid_prescription_count_90d=None,
        opioid_prescription_count_180d=None,
        opioid_prescriber_count_90d=None,
        opioid_prescriber_count_180d=None,
        pharmacy_count_90d=None,
        pharmacy_count_180d=None,
        current_mme=None,
        average_mme_30d=None,
        average_mme_90d=None,
        peak_mme_90d=None,
        mme_change_30d=None,
        mme_change_90d=None,
        mme_status=str(clinical_dict.get("mme_status") or "unavailable"),
        benzodiazepine_overlap_days_30d=None,
        benzodiazepine_overlap_days_90d=None,
        benzodiazepine_overlap_active=clinical_dict.get("benzodiazepine_overlap_active"),
        other_cns_depressant_overlap=clinical_dict.get("other_cns_depressant_overlap"),
        prior_overdose=clinical_dict.get("prior_overdose"),
        prior_opioid_adverse_event=clinical_dict.get("prior_opioid_adverse_event"),
        prior_oud=clinical_dict.get("prior_oud"),
        taps_status=clinical_dict.get("taps_status"),
        taps_result=clinical_dict.get("taps_result"),
        pain_score_current=clinical_dict.get("pain_score_current"),
        pain_score_change=clinical_dict.get("pain_score_change"),
        functional_status=clinical_dict.get("functional_status_current"),
        functional_improvement=clinical_dict.get("functional_improvement"),
        naloxone_consideration=clinical_dict.get("naloxone_consideration"),
        data_completeness=clinical_dict.get("data_completeness"),
        missing=list(clinical_dict.get("missing") or []),
        feature_version=OPIOID_ML_FEATURE_VERSION,
        clinical_feature_version=clinical_dict.get("feature_version"),
        leakage_filter_applied=True,
    )


def observation_window_from_snapshot(snapshot: dict[str, Any] | OpioidMLFeatureSnapshotV1) -> ObservationWindow:
    payload = snapshot.to_dict() if isinstance(snapshot, OpioidMLFeatureSnapshotV1) else dict(snapshot)
    return ObservationWindow(
        observation_start=str(payload["observation_start"]),
        observation_end=str(payload["observation_end"]),
        prediction_date=str(payload["prediction_date"]),
        observation_window_days=int(payload.get("observation_window_days") or 0),
    )


# --- V2: extends V1 with structured pain/function longitudinal fields (does not mutate V1). ---

OPIOID_ML_FEATURE_VERSION_V2 = "opioid_ml_features_v2"


@dataclass
class OpioidMLFeatureSnapshotV2(OpioidMLFeatureSnapshotV1):
    pain_score_prior: float | None = None
    pain_trend: str | None = None
    functional_status_prior: str | None = None
    functional_trend: str | None = None
    functional_goal_present: bool | None = None
    functional_goal_status: str | None = None
    treatment_benefit_status: str | None = None
    non_opioid_therapy_present: bool | None = None
    physical_therapy_present: bool | None = None
    procedure_history_present: bool | None = None
    specialist_involvement_present: bool | None = None
    pain_data_completeness: str | None = None
    function_data_completeness: str | None = None
    opioid_exposure_direction: str | None = None
    combined_pattern_id: str | None = None
    feature_version: str = OPIOID_ML_FEATURE_VERSION_V2


def build_ml_feature_snapshot_v2(
    *,
    patient_id: str | None,
    prediction_date: str,
    observations: list[dict[str, Any]] | None = None,
    current_medications: list[dict[str, Any]] | None = None,
    opioid_active_hint: bool | None = None,
    benzo_active_hint: bool | None = None,
    naloxone_consideration: bool | None = None,
    taps_status: str | None = None,
    taps_result: dict[str, Any] | None = None,
    observation_window_days: int = DEFAULT_OBSERVATION_WINDOW_DAYS,
    observation_start: str | None = None,
) -> OpioidMLFeatureSnapshotV2:
    """V2 snapshot with pain/function fields; V1 semantics unchanged."""
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.pain_function import (
        build_pain_function_features,
    )

    v1 = build_ml_feature_snapshot_v1(
        patient_id=patient_id,
        prediction_date=prediction_date,
        observations=observations,
        current_medications=current_medications,
        opioid_active_hint=opioid_active_hint,
        benzo_active_hint=benzo_active_hint,
        naloxone_consideration=naloxone_consideration,
        taps_status=taps_status,
        taps_result=taps_result,
        observation_window_days=observation_window_days,
        observation_start=observation_start,
    )
    window = build_observation_window(
        prediction_date,
        observation_window_days=observation_window_days,
        observation_start=observation_start,
    )
    safe_observations = filter_observations_for_prediction(
        observations,
        prediction_date=window.prediction_date,
        observation_start=window.observation_start,
    )
    pf = build_pain_function_features(
        patient_id=patient_id,
        as_of_date=window.prediction_date,
        observations=safe_observations,
    )
    base = v1.to_dict()
    base.update(
        {
            "pain_score_prior": pf.pain_score_prior,
            "pain_trend": pf.pain_trend,
            "functional_status_prior": pf.functional_status_prior,
            "functional_trend": pf.functional_trend,
            "functional_goal_present": pf.functional_goal_present,
            "functional_goal_status": pf.functional_goal_status,
            "treatment_benefit_status": pf.treatment_benefit_status,
            "non_opioid_therapy_present": pf.non_opioid_therapy_present,
            "physical_therapy_present": pf.physical_therapy_present,
            "procedure_history_present": pf.procedure_history_present,
            "specialist_involvement_present": pf.specialist_involvement_present,
            "pain_data_completeness": pf.pain_data_completeness,
            "function_data_completeness": pf.function_data_completeness,
            "opioid_exposure_direction": pf.opioid_exposure_direction,
            "combined_pattern_id": (pf.combined_pattern or {}).get("pattern_id"),
            "feature_version": OPIOID_ML_FEATURE_VERSION_V2,
            "functional_status": pf.functional_status_current,
            "functional_improvement": pf.functional_improvement,
            "pain_score_current": pf.pain_score_current,
            "pain_score_change": pf.pain_change,
        }
    )
    return OpioidMLFeatureSnapshotV2(**base)


def list_ml_feature_names_v2(*, include_metadata: bool = False) -> list[str]:
    """Research helper: ordered V2 field names for documentation and export audits.

    Does not change clinical behavior. Metadata fields (ids, windows, versions)
    are excluded by default so callers can distinguish predictors from provenance.
    """
    metadata = {
        "patient_id",
        "prediction_date",
        "observation_start",
        "observation_end",
        "observation_window_days",
        "feature_version",
        "clinical_feature_version",
        "leakage_filter_applied",
        "missing",
        "taps_result",
    }
    names = [field.name for field in OpioidMLFeatureSnapshotV2.__dataclass_fields__.values()]
    if include_metadata:
        return names
    return [name for name in names if name not in metadata]


# Study constants for the first research proposal (not clinically validated).
INCIDENT_OUD_180D_STUDY = {
    "study_id": "incident_oud_180d",
    "outcome": "incident_oud",
    "horizon_days": 180,
    "observation_window_days": 365,
    "feature_version": OPIOID_ML_FEATURE_VERSION_V2,
    "baseline_model": "logistic_regression",
    "status": "research_proposal",
    "predictor_status_required": "disabled",
}
