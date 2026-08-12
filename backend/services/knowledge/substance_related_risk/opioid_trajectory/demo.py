"""Synthetic demo observations for OpenRx Opioid Safety Trajectory.

Demonstrates durable chronological assessments with pain/function tracking.
Deterministic trajectory rules are not altered to force a particular label sequence.

Typical durable sequence under current governed escalators:
  Jan — Insufficient Data (single observation)
  Mar — Stable
  May — Stable (persistent pain / prolonged exposure are observational-only)
  Jul — Increasing Risk (benzo overlap + observational factors)
  Aug — Increasing Risk
"""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.engine import (
    assess_opioid_safety_trajectory,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.history import (
    get_opioid_trajectory_history,
)

DEMO_PATIENT_ID = "demo-opioid-safety-trajectory-v1"

DEMO_OBSERVATIONS: list[dict[str, Any]] = [
    {
        "observation_date": "2026-01-15",
        "opioid_medications": [{"name": "oxycodone", "rxclass_names": ["Opioid Agonists"]}],
        "benzodiazepine_medications": [],
        "pain_score": 8,
        "pain_scale": "0-10",
        "pain_diagnosis": "Lumbar radiculopathy",
        "pain_duration": "3 months",
        "functional_status": "limited",
        "functional_goal": "walk 20 minutes",
        "functional_goal_status": "not_achieved",
        "treatment_benefit_status": "unknown",
        "opioid_dose": None,
        "substance_use_history_status": "unknown",
        "source": "demo",
    },
    {
        "observation_date": "2026-03-15",
        "opioid_medications": [{"name": "oxycodone", "rxclass_names": ["Opioid Agonists"]}],
        "benzodiazepine_medications": [],
        "pain_score": 7,
        "pain_scale": "0-10",
        "pain_diagnosis": "Lumbar radiculopathy",
        "functional_status": "some_improvement",
        "functional_goal": "walk 20 minutes",
        "functional_goal_status": "partially_achieved",
        "treatment_benefit_status": "partial_benefit",
        "non_opioid_therapy": ["acetaminophen"],
        "opioid_dose": None,
        "source": "demo",
    },
    {
        "observation_date": "2026-05-15",
        "opioid_medications": [{"name": "oxycodone", "rxclass_names": ["Opioid Agonists"]}],
        "benzodiazepine_medications": [],
        "pain_score": 7,
        "pain_scale": "0-10",
        "pain_diagnosis": "Lumbar radiculopathy",
        "functional_status": "unchanged",
        "functional_goal": "walk 20 minutes",
        "functional_goal_status": "not_achieved",
        "treatment_benefit_status": "no_documented_improvement",
        "treatment_response": "pain not improved",
        "opioid_dose": None,
        "non_opioid_therapy": ["acetaminophen"],
        "physical_therapy": True,
        "source": "demo",
    },
    {
        "observation_date": "2026-07-15",
        "opioid_medications": [{"name": "oxycodone", "rxclass_names": ["Opioid Agonists"]}],
        "benzodiazepine_medications": [
            {"name": "lorazepam", "rxclass_names": ["Benzodiazepines"]}
        ],
        "pain_score": 7,
        "pain_scale": "0-10",
        "pain_diagnosis": "Lumbar radiculopathy",
        "functional_status": "limited",
        "functional_goal": "walk 20 minutes",
        "functional_goal_status": "not_achieved",
        "treatment_benefit_status": "no_documented_improvement",
        "opioid_dose": None,
        "physical_therapy": True,
        "specialist_involvement": ["pain management"],
        "source": "demo",
    },
    {
        "observation_date": "2026-08-12",
        "opioid_medications": [{"name": "oxycodone", "rxclass_names": ["Opioid Agonists"]}],
        "benzodiazepine_medications": [
            {"name": "lorazepam", "rxclass_names": ["Benzodiazepines"]}
        ],
        "pain_score": 7,
        "pain_scale": "0-10",
        "pain_diagnosis": "Lumbar radiculopathy",
        "functional_status": "limited",
        "functional_goal": "walk 20 minutes",
        "functional_goal_status": "not_achieved",
        "treatment_benefit_status": "no_documented_improvement",
        "opioid_dose": None,
        "physical_therapy": True,
        "specialist_involvement": ["pain management"],
        "source": "demo",
    },
]


def build_demo_trajectory_history(*, persist: bool = False) -> dict[str, Any]:
    """Rebuild chronological assessments; optionally write durable history."""
    snapshots: list[dict[str, Any]] = []
    for index, observation in enumerate(DEMO_OBSERVATIONS):
        window = DEMO_OBSERVATIONS[: index + 1]
        result = assess_opioid_safety_trajectory(
            patient_id=DEMO_PATIENT_ID,
            as_of_date=observation["observation_date"],
            observations=window,
            opioid_active_hint=True,
            benzo_active_hint=bool(observation.get("benzodiazepine_medications")),
            persist=persist,
            load_persisted_history=persist,
        )
        assessment = result["assessment"]
        pf = result.get("pain_function") or assessment.get("features", {}).get("pain_function") or {}
        snapshots.append(
            {
                "assessment_date": assessment["assessment_date"],
                "trajectory": assessment["trajectory"],
                "direction": assessment["direction"],
                "pain_trend": pf.get("pain_trend"),
                "functional_trend": pf.get("functional_trend"),
                "treatment_benefit_status": pf.get("treatment_benefit_status"),
                "combined_pattern": (pf.get("combined_pattern") or {}).get("pattern_id"),
                "factor_ids": [
                    f["factor_id"]
                    for f in assessment["contributing_factors"]
                    if f.get("status") == "active"
                ],
            }
        )

    durable = get_opioid_trajectory_history(DEMO_PATIENT_ID) if persist else None
    final = assess_opioid_safety_trajectory(
        patient_id=DEMO_PATIENT_ID,
        as_of_date=DEMO_OBSERVATIONS[-1]["observation_date"],
        observations=DEMO_OBSERVATIONS,
        opioid_active_hint=True,
        benzo_active_hint=True,
        persist=persist,
        load_persisted_history=persist,
    )
    return {
        "patient_id": DEMO_PATIENT_ID,
        "feature_name": "OpenRx Opioid Safety Trajectory",
        "label_note": (
            "Synthetic demo — not a clinical diagnosis; not an OUD determination. "
            "Pain/function trends are descriptive. May sequence skips emerging_concern when "
            "benzo arrives with observational factors."
        ),
        "snapshots": snapshots,
        "persisted_history": durable,
        "final": final,
    }
