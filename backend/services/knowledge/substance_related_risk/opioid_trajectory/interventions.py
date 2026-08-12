"""Governed clinical considerations for Opioid Safety Trajectory.

Does not prescribe taper schedules, diagnose OUD, or invent missing history.
"""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.models import (
    TrajectoryFactor,
)


def build_clinical_considerations(
    *,
    trajectory: str,
    factors: list[TrajectoryFactor],
    features: dict[str, Any],
) -> list[dict[str, Any]]:
    if trajectory == "insufficient_data" and features.get("opioid_active") is not True:
        return []

    factor_ids = {f.factor_id for f in factors if f.status == "active"}
    pf = features.get("pain_function") or {}
    considerations: list[dict[str, Any]] = []

    pain_function_signal = any(
        fid
        in factor_ids
        for fid in {
            "persistent_pain_despite_therapy",
            "worsening_documented_pain",
            "lack_of_documented_functional_improvement",
            "worsening_documented_function",
            "no_documented_treatment_benefit",
        }
    ) or bool((pf.get("combined_pattern") or {}).get("pattern_id"))

    if trajectory in {"emerging_concern", "increasing_risk", "high_concern", "stable"}:
        items = [
            "Reassess the current pain diagnosis and whether symptoms have changed.",
            "Determine whether additional evaluation of the underlying pain condition is appropriate.",
            "Review previous diagnostic workup when available; do not invent missing imaging or labs.",
            "Better understanding of the underlying pain condition may create opportunities to improve pain control, function, and medication safety.",
        ]
        if pain_function_signal:
            items.extend(
                [
                    "Review pain and functional response over time using documented observations.",
                    "Review treatment goals and whether documented benefit continues to outweigh risks.",
                ]
            )
        considerations.append(
            {
                "category": "pain_underlying_condition",
                "title": "Reassess the source of pain",
                "items": items,
                "note": "Resolving the root cause does not guarantee prevention of OUD. Persistent pain does not mean OUD.",
            }
        )
        considerations.append(
            {
                "category": "treatment_review",
                "title": "Treatment review",
                "items": [
                    "Review whether opioid therapy is meeting treatment goals.",
                    "Reassess benefits and risks of current opioid therapy.",
                    "Consider whether non-opioid or multimodal approaches are appropriate when clinically indicated.",
                    "Review concurrent medications, including CNS-depressant combinations.",
                ],
                "note": (
                    "Do not abruptly discontinue opioids based on this trajectory finding alone. "
                    "Do not state that opioid therapy has failed unless separately governed logic supports that determination. "
                    "Individualized taper instructions are not generated here."
                ),
            }
        )
        considerations.append(
            {
                "category": "opioid_safety",
                "title": "Opioid safety",
                "items": [
                    "Review overdose-related risk in clinical context.",
                    "Review naloxone consideration using existing OpenRx substance-related risk guidance when applicable.",
                    "Review concurrent benzodiazepine or other CNS depressant exposure when present.",
                    "Consider patient and caregiver opioid safety education.",
                ],
            }
        )

    if trajectory in {"emerging_concern", "increasing_risk", "high_concern"} or (
        "validated_substance_screening" in factor_ids
        or "prior_oud" in factor_ids
        or "prior_overdose" in factor_ids
    ):
        considerations.append(
            {
                "category": "further_assessment",
                "title": "Further assessment",
                "items": [
                    "Additional validated substance-use or opioid-use-disorder assessment may be appropriate when clinically indicated.",
                    "Use existing OpenRx TAPS / screening workflows when available; do not diagnose OUD from trajectory alone.",
                ],
            }
        )

    if (
        trajectory in {"increasing_risk", "high_concern"}
        or "persistent_pain_despite_therapy" in factor_ids
        or pain_function_signal
    ):
        considerations.append(
            {
                "category": "specialist_evaluation",
                "title": "Specialist involvement",
                "items": [
                    "Consider specialist evaluation when clinically appropriate (for example pain management, physical medicine and rehabilitation, or specialty care aligned with the underlying diagnosis).",
                    "Consider addiction-medicine evaluation when supported by clinical findings—not merely because the patient receives opioids.",
                    "Persistent pain despite ongoing treatment and a concerning opioid-safety trajectory may warrant additional evaluation of both the underlying pain condition and medication-related risk.",
                ],
            }
        )

    if features.get("missing") or pf.get("missing"):
        gap_fields = list(dict.fromkeys(list(features.get("missing") or []) + list(pf.get("missing") or [])))
        considerations.append(
            {
                "category": "data_gaps",
                "title": "Missing information affecting certainty",
                "items": [
                    f"Unavailable structured fields: {', '.join(gap_fields)}.",
                    "Missing data must not be interpreted as negative findings (for example missing pain score ≠ pain controlled; missing function ≠ no improvement).",
                ],
            }
        )

    return considerations


def build_persistent_pain_panel(
    *,
    observations: list[dict[str, Any]],
    features: dict[str, Any],
    trajectory: str,
) -> dict[str, Any]:
    """Clinician panel: Persistent Pain / Further Evaluation — no invented evaluations."""
    pf = features.get("pain_function") or {}
    show = trajectory in {"emerging_concern", "increasing_risk", "high_concern"} or bool(
        features.get("pain_score_current") is not None
        or features.get("pain_diagnosis")
        or features.get("functional_status_current")
        or pf
    )
    if not show:
        return {
            "title": "Persistent Pain / Further Evaluation",
            "applicable": False,
            "summary": None,
            "sections": {},
        }

    latest = observations[-1] if observations else {}
    combined = pf.get("combined_pattern") or {}

    sections = {
        "pain": {
            "diagnosis": features.get("pain_diagnosis") or pf.get("pain_diagnosis") or latest.get("pain_diagnosis"),
            "duration": features.get("pain_duration") or pf.get("pain_duration") or latest.get("pain_duration"),
            "current_score": features.get("pain_score_current") if features.get("pain_score_current") is not None else pf.get("pain_score_current"),
            "prior_score": features.get("pain_score_previous") if features.get("pain_score_previous") is not None else pf.get("pain_score_prior"),
            "descriptive_change": features.get("pain_score_change") if features.get("pain_score_change") is not None else pf.get("pain_change"),
            "trend": features.get("pain_trend") or pf.get("pain_trend") or "unavailable",
            "trend_note": "Descriptive trend only — not labeled clinically significant without governed evidence.",
            "data_completeness": pf.get("pain_data_completeness"),
        },
        "function": {
            "current_status": features.get("functional_status_current") or pf.get("functional_status_current"),
            "prior_status": features.get("functional_status_previous") or pf.get("functional_status_prior"),
            "trend": features.get("functional_trend") or pf.get("functional_trend") or "unavailable",
            "functional_goal": features.get("functional_goal") or pf.get("functional_goal"),
            "functional_goal_status": features.get("functional_goal_status") or pf.get("functional_goal_status"),
            "data_completeness": pf.get("function_data_completeness"),
            "note": "Missing function must not be reported as lack of improvement.",
        },
        "treatment_response": {
            "documented_benefit": features.get("treatment_benefit_status") or pf.get("treatment_benefit_status") or "unknown",
            "current_opioid_therapy": list(features.get("current_opioid_medications") or []),
            "non_opioid_therapies": list(pf.get("non_opioid_therapies") or latest.get("non_opioid_therapy") or []),
            "patient_reported_improvement": pf.get("patient_reported_improvement"),
        },
        "prior_evaluation": {
            "physical_therapy": pf.get("physical_therapy_present") if pf.get("physical_therapy_present") is not None else latest.get("physical_therapy"),
            "procedures": list(pf.get("procedures") or latest.get("procedures") or []),
            "specialist_involvement": list(pf.get("specialists") or latest.get("specialist_involvement") or []),
            "imaging_labs": latest.get("imaging_labs"),
        },
        "data_gaps": {
            "missing": list(dict.fromkeys(list(features.get("missing") or []) + list(pf.get("missing") or []))),
            "note": "Unknown fields remain unknown.",
        },
        "combined_pattern": {
            "pattern_id": combined.get("pattern_id"),
            "clinician_wording": combined.get("clinician_wording"),
            "clinical_role": combined.get("clinical_role") or "observational_only",
        },
    }

    return {
        "title": "Persistent Pain / Further Evaluation",
        "applicable": True,
        "summary": (
            "Summarizes available structured pain, function, and treatment-response information "
            "to help ask: why is this patient still in pain, and is treatment helping? "
            "Does not invent missing evaluations, recommend diagnostic tests automatically, "
            "or equate persistent pain with OUD."
        ),
        "sections": sections,
        # Backward-compatible flat fields for older UI consumers.
        "fields": {
            "current_pain_diagnosis": sections["pain"]["diagnosis"],
            "pain_duration": sections["pain"]["duration"],
            "pain_score_current": sections["pain"]["current_score"],
            "pain_score_previous": sections["pain"]["prior_score"],
            "pain_trend": sections["pain"]["trend"],
            "functional_status_current": sections["function"]["current_status"],
            "functional_trend": sections["function"]["trend"],
            "functional_goal": sections["function"]["functional_goal"],
            "treatment_benefit_status": sections["treatment_response"]["documented_benefit"],
            "current_opioid_therapy": sections["treatment_response"]["current_opioid_therapy"],
            "non_opioid_therapies": sections["treatment_response"]["non_opioid_therapies"],
            "physical_therapy": sections["prior_evaluation"]["physical_therapy"],
            "procedures": sections["prior_evaluation"]["procedures"],
            "specialist_evaluations": sections["prior_evaluation"]["specialist_involvement"],
            "imaging_labs": sections["prior_evaluation"]["imaging_labs"],
            "combined_pattern_wording": sections["combined_pattern"]["clinician_wording"],
        },
    }


def build_patient_presentation(
    *,
    trajectory: str,
    features: dict[str, Any],
) -> dict[str, Any]:
    """Non-stigmatizing patient-facing payload — no addiction/OUD probability language."""
    if features.get("opioid_active") is not True:
        return {
            "show": False,
            "title": "Medication Safety",
            "summary": None,
            "bullets": [],
            "actions": [],
        }

    pf = features.get("pain_function") or {}
    has_pf = bool(
        features.get("pain_score_current") is not None
        or features.get("functional_status_current")
        or pf.get("pain_trend") not in {None, "unavailable"}
        or pf.get("functional_trend") not in {None, "unavailable"}
    )

    if trajectory == "insufficient_data":
        summary = (
            "Your care team may review your pain medicines as more information becomes available. "
            "This is not a diagnosis."
        )
    elif has_pf:
        summary = (
            "Your care team may want to review how well your current treatment is helping "
            "with pain and daily activities."
        )
    elif trajectory == "stable":
        summary = (
            "Your medication history is being monitored for safety. "
            "Talk with your healthcare professional about how well your treatment is working."
        )
    else:
        summary = (
            "Your medication history includes changes that may be worth discussing with your healthcare professional."
        )

    return {
        "show": True,
        "title": "Medication Safety",
        "summary": summary,
        "bullets": [
            "how well your current treatment is controlling your pain",
            "how your medications are working together",
            "whether your treatment goals are being met",
            "whether other treatment approaches may help",
            "how treatment is affecting daily activities",
        ],
        "actions": [
            {"id": "review_with_clinician", "label": "Review with my healthcare professional"},
            {"id": "learn_opioid_safety", "label": "Learn about opioid medication safety"},
            {"id": "trusted_resources", "label": "View trusted resources"},
            {"id": "discuss_goals", "label": "Discuss pain treatment goals"},
        ],
        "forbidden_language_note": (
            "Patient UI must not show OUD likelihood percentages or stigmatizing labels."
        ),
    }
