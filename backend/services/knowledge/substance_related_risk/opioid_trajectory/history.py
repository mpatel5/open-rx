"""Retrieve persisted Opioid Safety Trajectory history for clinical display."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.store import (
    get_opioid_trajectory_store,
)


def _state_label(state: str) -> str:
    return {
        "insufficient_data": "Insufficient Data",
        "stable": "Stable",
        "emerging_concern": "Emerging Concern",
        "increasing_risk": "Increasing Risk",
        "high_concern": "High Concern",
    }.get(state, state)


def _direction_label(direction: str) -> str:
    return {
        "improving": "Improving",
        "stable": "Stable",
        "worsening": "Worsening",
        "insufficient_history": "Insufficient history",
    }.get(direction, direction)


def get_opioid_trajectory_history(
    patient_id: str,
    *,
    limit: int | None = None,
    include_internal_ml_fields: bool = False,
) -> dict[str, Any]:
    """Chronological persisted assessments for a patient.

    Does not invent prior states. A single assessment is reported as insufficient
    longitudinal history for timeline visualization purposes.
    """
    if not patient_id:
        return {
            "patient_id": patient_id,
            "assessments": [],
            "timeline": [],
            "insufficient_longitudinal_history": True,
            "count": 0,
        }

    store = get_opioid_trajectory_store()
    records = store.list_assessments_for_patient(patient_id, limit=limit)
    assessments: list[dict[str, Any]] = []
    for record in records:
        entry = {
            "id": record.get("id"),
            "assessment_id": record.get("assessment_id"),
            "assessment_date": record.get("assessment_date"),
            "trajectory": record.get("trajectory_state"),
            "direction": record.get("trajectory_direction"),
            "trajectory_state_label": _state_label(str(record.get("trajectory_state") or "")),
            "trajectory_direction_label": _direction_label(
                str(record.get("trajectory_direction") or "")
            ),
            "data_completeness": record.get("data_completeness"),
            "rule_version": record.get("rule_version"),
            "feature_version": record.get("feature_version"),
            "factors": record.get("factors") or [],
            "missing_data": record.get("missing_data") or [],
            "created_at": record.get("created_at"),
        }
        if include_internal_ml_fields:
            entry["ml_feature_version"] = record.get("ml_feature_version")
            entry["model_status"] = record.get("model_status")
            entry["research_subject_key"] = record.get("research_subject_key")
        assessments.append(entry)

    timeline = [
        {
            "assessment_date": item["assessment_date"],
            "trajectory": item["trajectory"],
            "label": item["trajectory_state_label"],
        }
        for item in assessments
    ]
    return {
        "patient_id": patient_id,
        "assessments": assessments,
        "timeline": timeline,
        "insufficient_longitudinal_history": len(assessments) < 2,
        "count": len(assessments),
    }


def assessments_as_prior_payloads(patient_id: str) -> list[dict[str, Any]]:
    """Map persisted rows into engine prior_assessments shape."""
    history = get_opioid_trajectory_history(patient_id, include_internal_ml_fields=False)
    priors: list[dict[str, Any]] = []
    for item in history["assessments"]:
        priors.append(
            {
                "assessment_id": item.get("assessment_id"),
                "assessment_date": item.get("assessment_date"),
                "trajectory": item.get("trajectory"),
                "direction": item.get("direction"),
                "contributing_factors": item.get("factors") or [],
                "data_completeness": item.get("data_completeness"),
                "missing": item.get("missing_data") or [],
                "rule_version": item.get("rule_version"),
                "features": {"feature_version": item.get("feature_version")},
            }
        )
    return priors
