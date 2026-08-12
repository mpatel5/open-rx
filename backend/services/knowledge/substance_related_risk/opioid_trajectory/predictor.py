"""Future predictive-model interface for opioid-related outcomes.

Experimental predictors are disabled by default and must never change clinical
severity, diagnose OUD, or surface patient-facing probabilities.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


SUPPORTED_OUTCOMES = (
    "incident_oud",
    "overdose",
    "persistent_opioid_use",
    "escalating_opioid_exposure",
    "unsafe_medication_combination",
)

PREDICTOR_STATUSES = (
    "disabled",
    "experimental",
    "retrospective_validation",
    "clinically_validated",
)


class OpioidRiskPredictor(ABC):
    """Plug-in interface for future validated predictive models."""

    @abstractmethod
    def predict(
        self,
        patient_features: dict[str, Any],
        prediction_date: str,
        prediction_horizon: int,
        *,
        outcome: str = "incident_oud",
        observation_start: str | None = None,
        observation_end: str | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError


class DisabledOpioidRiskPredictor(OpioidRiskPredictor):
    """Production default — no probabilities, no clinical side effects."""

    model_name = "opioid_risk_predictor"
    model_version = None
    status = "disabled"

    def predict(
        self,
        patient_features: dict[str, Any],
        prediction_date: str,
        prediction_horizon: int,
        *,
        outcome: str = "incident_oud",
        observation_start: str | None = None,
        observation_end: str | None = None,
    ) -> dict[str, Any]:
        if outcome not in SUPPORTED_OUTCOMES:
            outcome = "incident_oud"
        feature_version = None
        if isinstance(patient_features, dict):
            feature_version = patient_features.get("feature_version")
        return {
            "outcome": outcome,
            "prediction_date": prediction_date,
            "prediction_horizon_days": int(prediction_horizon),
            "observation_start": observation_start,
            "observation_end": observation_end or prediction_date,
            "outcome_window_start": prediction_date,
            "outcome_window_end": None,
            "probability": None,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "feature_version": feature_version,
            "training_cohort_version": None,
            "calibration_version": None,
            "validation_status": "not_validated",
            "status": self.status,
            "explanations": [],
            "clinical_guardrails": {
                "may_change_trajectory_state": False,
                "may_trigger_referral": False,
                "may_diagnose_oud": False,
                "may_show_patient_probability": False,
                "may_trigger_treatment_change": False,
            },
        }
