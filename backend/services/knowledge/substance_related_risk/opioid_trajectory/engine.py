"""Deterministic Opioid Safety Trajectory engine.

Classification uses transparent clinical rules. Factors without governed
evidence may be detected and displayed but must not independently escalate
clinical state.
"""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.feature_builder import (
    build_opioid_trajectory_features,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.interventions import (
    build_clinical_considerations,
    build_patient_presentation,
    build_persistent_pain_panel,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.models import (
    RULE_VERSION,
    TrajectoryAssessment,
    TrajectoryFactor,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.predictor import (
    DisabledOpioidRiskPredictor,
)

# Ordered severity for direction comparison only (not weighted scoring).
_STATE_RANK = {
    "insufficient_data": 0,
    "stable": 1,
    "emerging_concern": 2,
    "increasing_risk": 3,
    "high_concern": 4,
}

# Governed escalators: align with existing substance_related_risk evidence patterns
# (opioid+benzo concurrent CNS; documented overdose / OUD history).
GOVERNED_ESCALATOR_IDS = frozenset(
    {
        "opioid_benzo_overlap",
        "prior_overdose",
        "prior_oud",
        "prior_opioid_adverse_event",
    }
)


def _today_iso() -> str:
    return date.today().isoformat()


def _assessment_id(patient_id: str | None, assessment_date: str, trajectory: str) -> str:
    seed = f"{patient_id or 'unknown'}|{assessment_date}|{trajectory}|{RULE_VERSION}"
    return "ost_" + hashlib.sha256(seed.encode()).hexdigest()[:16]


def _factor(
    factor_id: str,
    *,
    status: str,
    change: str,
    label: str,
    clinical_role: str,
    medications: list[str] | None = None,
    evidence: list[dict[str, Any]] | None = None,
    detail: str | None = None,
) -> TrajectoryFactor:
    return TrajectoryFactor(
        factor_id=factor_id,
        status=status,
        change=change,
        label=label,
        clinical_role=clinical_role,
        medications=list(medications or []),
        evidence=list(evidence or []),
        detail=detail,
    )


def _detect_factors(
    features: dict[str, Any],
    *,
    previous_factor_ids: set[str] | None = None,
) -> list[TrajectoryFactor]:
    previous = previous_factor_ids or set()
    factors: list[TrajectoryFactor] = []

    def change_for(fid: str, active: bool) -> str:
        if not active:
            return "resolved" if fid in previous else "unchanged"
        if fid not in previous:
            return "new"
        return "unchanged"

    if features.get("benzodiazepine_overlap_active") is True:
        meds = list(features.get("current_opioid_medications") or []) + list(
            features.get("current_benzodiazepine_medications") or []
        )
        factors.append(
            _factor(
                "opioid_benzo_overlap",
                status="active",
                change=change_for("opioid_benzo_overlap", True),
                label="Opioid and benzodiazepine exposure overlap",
                clinical_role="governed_escalator",
                medications=meds,
                evidence=[
                    {
                        "source": "FDA / CDC concurrent CNS depressant safety pattern",
                        "note": "Aligned with existing OpenRx concurrent CNS candidate criterion evidence; does not diagnose misuse or OUD.",
                    }
                ],
                detail="Concurrent opioid and benzodiazepine exposure may increase overdose-related risk and warrants clinical review.",
            )
        )

    if features.get("other_cns_depressant_overlap") is True:
        factors.append(
            _factor(
                "other_cns_depressant_overlap",
                status="active",
                change=change_for("other_cns_depressant_overlap", True),
                label="Other CNS depressant overlap with opioid therapy",
                clinical_role="observational_only",
                detail="Detected as an observational safety signal; does not independently change trajectory state in v1.",
            )
        )

    if features.get("prior_overdose") is True:
        factors.append(
            _factor(
                "prior_overdose",
                status="active",
                change=change_for("prior_overdose", True),
                label="Documented prior overdose",
                clinical_role="governed_escalator",
                detail="Prior overdose is a high-importance safety history factor when explicitly documented.",
            )
        )

    if features.get("prior_oud") is True:
        factors.append(
            _factor(
                "prior_oud",
                status="active",
                change=change_for("prior_oud", True),
                label="Documented opioid use disorder history",
                clinical_role="governed_escalator",
                detail="Uses explicitly documented OUD history only; trajectory does not newly diagnose OUD.",
            )
        )

    if features.get("prior_opioid_adverse_event") is True:
        factors.append(
            _factor(
                "prior_opioid_adverse_event",
                status="active",
                change=change_for("prior_opioid_adverse_event", True),
                label="Prior opioid-related adverse event",
                clinical_role="governed_escalator",
            )
        )

    if features.get("opioid_active") and features.get("dated_observation_count", 0) >= 3:
        # Prolonged exposure is observational until duration thresholds are governed.
        factors.append(
            _factor(
                "prolonged_opioid_exposure",
                status="active",
                change=change_for("prolonged_opioid_exposure", True),
                label="Repeated opioid exposure across multiple observations",
                clinical_role="observational_only",
                detail="Observational pattern only; day-count thresholds are not governed and do not escalate state alone.",
            )
        )

    opioid_prescriber_count = features.get("opioid_prescriber_count_90d")
    if opioid_prescriber_count is not None and opioid_prescriber_count >= 2:
        factors.append(
            _factor(
                "multiple_prescribers",
                status="active",
                change=change_for("multiple_prescribers", True),
                label="Multiple opioid prescribers observed",
                clinical_role="observational_only",
                detail="May be clinically legitimate; not treated as evidence of opioid misuse.",
            )
        )

    pharmacy_count = features.get("pharmacy_count_90d")
    if pharmacy_count is not None and pharmacy_count >= 2:
        factors.append(
            _factor(
                "multiple_pharmacies",
                status="active",
                change=change_for("multiple_pharmacies", True),
                label="Multiple dispensing pharmacies observed",
                clinical_role="observational_only",
                detail="May be clinically legitimate; not treated as evidence of opioid misuse.",
            )
        )

    if features.get("pain_trend") == "worsening":
        factors.append(
            _factor(
                "worsening_documented_pain",
                status="active",
                change=change_for("worsening_documented_pain", True),
                label="Worsening documented pain (descriptive)",
                clinical_role="observational_only",
                detail="Descriptive numeric/status trend only; not a governed clinically-significant threshold.",
            )
        )

    pain_current = features.get("pain_score_current")
    pain_previous = features.get("pain_score_previous")
    pain_trend = features.get("pain_trend")
    if (
        pain_current is not None
        and pain_previous is not None
        and pain_trend in {"stable", "worsening"}
        and float(pain_current) >= 4
    ):
        factors.append(
            _factor(
                "persistent_pain_despite_therapy",
                status="active",
                change=change_for("persistent_pain_despite_therapy", True),
                label="Persistent documented pain across observations",
                clinical_role="observational_only",
                detail="Pain not improving does not imply OUD; supports reassessment of pain and treatment response when documented.",
            )
        )

    if features.get("functional_trend") == "worsening":
        factors.append(
            _factor(
                "worsening_documented_function",
                status="active",
                change=change_for("worsening_documented_function", True),
                label="Worsening documented function (descriptive)",
                clinical_role="observational_only",
                detail="Only when functional status/score is explicitly documented as worsening.",
            )
        )

    if features.get("functional_improvement") is False or features.get("functional_trend") in {
        "stable",
        "worsening",
    }:
        # Only emit lack-of-improvement when function data exists (not when unknown).
        if features.get("functional_trend") not in {None, "unavailable", "insufficient_history"}:
            factors.append(
                _factor(
                    "lack_of_documented_functional_improvement",
                    status="active",
                    change=change_for("lack_of_documented_functional_improvement", True),
                    label="Lack of documented functional improvement",
                    clinical_role="observational_only",
                    detail="Only when functional status is explicitly documented as not improving. Missing function ≠ no improvement.",
                )
            )

    if features.get("treatment_benefit_status") == "no_documented_improvement":
        factors.append(
            _factor(
                "no_documented_treatment_benefit",
                status="active",
                change=change_for("no_documented_treatment_benefit", True),
                label="No documented treatment benefit",
                clinical_role="observational_only",
                detail="Means documentation does not show improvement — not an automatic determination that therapy failed.",
            )
        )

    combined = (features.get("pain_function") or {}).get("combined_pattern") or features.get(
        "combined_pattern"
    )
    if isinstance(combined, dict) and combined.get("pattern_id"):
        factors.append(
            _factor(
                str(combined["pattern_id"]),
                status="active",
                change=change_for(str(combined["pattern_id"]), True),
                label="Combined opioid exposure and pain/function pattern",
                clinical_role="observational_only",
                detail=combined.get("clinician_wording") or combined.get("note"),
            )
        )

    if features.get("naloxone_consideration") is True:
        factors.append(
            _factor(
                "naloxone_consideration",
                status="active",
                change=change_for("naloxone_consideration", True),
                label="Naloxone consideration from substance-related risk",
                clinical_role="observational_only",
                detail="Reuses existing OpenRx naloxone consideration; does not escalate trajectory state alone.",
            )
        )

    if features.get("taps_status") and str(features.get("taps_status")).lower() not in {
        "not_indicated",
        "incomplete",
        "unknown",
        "",
    }:
        factors.append(
            _factor(
                "validated_substance_screening",
                status="active",
                change=change_for("validated_substance_screening", True),
                label="Validated substance-use screening status available",
                clinical_role="observational_only",
                detail="Integrates existing screening infrastructure; does not diagnose OUD.",
            )
        )

    return factors


def _classify(
    *,
    features: dict[str, Any],
    factors: list[TrajectoryFactor],
) -> str:
    opioid_active = features.get("opioid_active")
    if opioid_active is not True:
        return "insufficient_data"

    dated = int(features.get("dated_observation_count") or 0)
    if dated < 2:
        return "insufficient_data"

    active_governed = [
        f for f in factors if f.status == "active" and f.factor_id in GOVERNED_ESCALATOR_IDS
    ]
    high = {f.factor_id for f in active_governed} & {
        "prior_overdose",
        "prior_oud",
        "prior_opioid_adverse_event",
    }
    if high:
        return "high_concern"

    has_benzo = any(f.factor_id == "opioid_benzo_overlap" for f in active_governed)
    observational_active = [
        f for f in factors if f.status == "active" and f.clinical_role == "observational_only"
    ]
    # Transparent rule: benzo overlap + additional documented worsening pattern → increasing_risk
    # Benzo overlap alone → emerging_concern
    # Observational-only factors never escalate alone.
    if has_benzo and observational_active:
        return "increasing_risk"
    if has_benzo:
        return "emerging_concern"
    return "stable"


def _direction(
    *,
    trajectory: str,
    history: list[dict[str, Any]] | None,
) -> str:
    if not history:
        return "insufficient_history"
    previous = history[-1]
    prev_state = str(previous.get("trajectory") or "insufficient_data")
    if prev_state not in _STATE_RANK or trajectory not in _STATE_RANK:
        return "insufficient_history"
    # Moving out of insufficient_data into a classified state is not "worsening".
    if prev_state == "insufficient_data" and trajectory != "insufficient_data":
        return "insufficient_history"
    if _STATE_RANK[trajectory] > _STATE_RANK[prev_state]:
        return "worsening"
    if _STATE_RANK[trajectory] < _STATE_RANK[prev_state]:
        return "improving"
    return "stable"


def assess_opioid_safety_trajectory(
    *,
    patient_id: str | None = None,
    as_of_date: str | None = None,
    observations: list[dict[str, Any]] | None = None,
    current_medications: list[dict[str, Any]] | None = None,
    opioid_active_hint: bool | None = None,
    benzo_active_hint: bool | None = None,
    naloxone_consideration: bool | None = None,
    taps_status: str | None = None,
    taps_result: dict[str, Any] | None = None,
    prior_assessments: list[dict[str, Any]] | None = None,
    evidence_version: str | None = None,
    include_predictor: bool = True,
    persist: bool = False,
    load_persisted_history: bool = False,
    observation_window_days: int = 365,
    source_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run feature build + deterministic classification; optionally persist.

    Deterministic classification rules are unchanged. Persistence stores immutable
    historical assessments keyed by patient_id + assessment_date + rule/feature versions.
    """
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.history import (
        assessments_as_prior_payloads,
        get_opioid_trajectory_history,
    )
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.ml_features import (
        build_ml_feature_snapshot_v2,
    )
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.store import (
        get_opioid_trajectory_store,
    )
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.windows import (
        filter_records_on_or_before,
    )

    assessment_date = as_of_date or _today_iso()

    # Clinical feature build also ignores future-dated observations relative to as_of.
    safe_observations = filter_records_on_or_before(
        observations,
        as_of_date=assessment_date,
        undated_policy="include",
    )
    # Prefer typed dict observations for ML windowing.
    dict_observations = [obs for obs in (safe_observations or []) if isinstance(obs, dict)]

    history = [dict(item) for item in (prior_assessments or [])]
    if load_persisted_history and patient_id and not history:
        history = assessments_as_prior_payloads(patient_id)
        # Do not use future persisted assessments relative to this assessment_date.
        history = [
            item
            for item in history
            if str(item.get("assessment_date") or "") <= assessment_date
            and str(item.get("assessment_date") or "") != assessment_date
        ]

    features_obj = build_opioid_trajectory_features(
        patient_id=patient_id,
        as_of_date=assessment_date,
        observations=safe_observations,
        current_medications=current_medications,
        opioid_active_hint=opioid_active_hint,
        benzo_active_hint=benzo_active_hint,
        naloxone_consideration=naloxone_consideration,
        taps_status=taps_status,
        taps_result=taps_result,
    )
    features = features_obj.to_dict()

    previous_factor_ids: set[str] = set()
    if history:
        for factor in history[-1].get("contributing_factors") or []:
            if isinstance(factor, dict) and factor.get("status") == "active":
                previous_factor_ids.add(str(factor.get("factor_id")))

    factors = _detect_factors(features, previous_factor_ids=previous_factor_ids)
    trajectory = _classify(features=features, factors=factors)
    direction = _direction(trajectory=trajectory, history=history)

    predictor_payload = None
    if include_predictor:
        predictor = DisabledOpioidRiskPredictor()
        predictor_payload = predictor.predict(
            patient_features=features,
            prediction_date=assessment_date,
            prediction_horizon=180,
        )

    considerations = build_clinical_considerations(
        trajectory=trajectory,
        factors=factors,
        features=features,
    )
    persistent_pain = build_persistent_pain_panel(
        observations=dict_observations,
        features=features,
        trajectory=trajectory,
    )
    patient_presentation = build_patient_presentation(
        trajectory=trajectory,
        features=features,
    )

    assessment = TrajectoryAssessment(
        assessment_id=_assessment_id(patient_id, assessment_date, trajectory),
        patient_id=patient_id,
        assessment_date=assessment_date,
        trajectory=trajectory,
        direction=direction,
        contributing_factors=factors,
        data_completeness=str(features.get("data_completeness") or "insufficient"),
        missing=list(features.get("missing") or []),
        clinical_considerations=considerations,
        persistent_pain_panel=persistent_pain,
        patient_presentation=patient_presentation,
        features=features,
        evidence_version=evidence_version,
        rule_version=RULE_VERSION,
        model_version=None,
        predictor_status=str((predictor_payload or {}).get("status") or "disabled"),
    )
    assessment_dict = assessment.to_dict()

    ml_snapshot = build_ml_feature_snapshot_v2(
        patient_id=patient_id,
        prediction_date=assessment_date,
        observations=dict_observations,
        current_medications=current_medications,
        opioid_active_hint=opioid_active_hint,
        benzo_active_hint=benzo_active_hint,
        naloxone_consideration=naloxone_consideration,
        taps_status=taps_status,
        taps_result=taps_result,
        observation_window_days=observation_window_days,
    ).to_dict()
    pain_function_snapshot = dict(features.get("pain_function") or {})

    persistence_result = None
    if persist and patient_id:
        store = get_opioid_trajectory_store()
        persistence_result = store.persist_assessment(
            assessment=assessment_dict,
            ml_snapshot=ml_snapshot,
            pain_function_snapshot=pain_function_snapshot or None,
            source_context=source_context
            or {
                "evidence_version": evidence_version,
                "observation_window_days": observation_window_days,
            },
        )

    # Prefer durable history when available after persist; else in-memory chain.
    if patient_id and (persist or load_persisted_history):
        durable = get_opioid_trajectory_history(patient_id)
        if durable["count"]:
            full_history = [
                {
                    "assessment_id": item.get("assessment_id"),
                    "assessment_date": item.get("assessment_date"),
                    "trajectory": item.get("trajectory"),
                    "direction": item.get("direction"),
                    "contributing_factors": item.get("factors") or [],
                    "data_completeness": item.get("data_completeness"),
                    "rule_version": item.get("rule_version"),
                    "features": {"feature_version": item.get("feature_version")},
                }
                for item in durable["assessments"]
                if str(item.get("assessment_date") or "") <= assessment_date
            ]
            # Ensure current assessment present even if persist skipped (no patient write).
            if not any(
                item.get("assessment_date") == assessment_date
                and item.get("trajectory") == trajectory
                for item in full_history
            ):
                full_history = full_history + [assessment_dict]
        else:
            full_history = history + [assessment_dict]
    else:
        full_history = history + [assessment_dict]

    what_changed = [
        {
            "factor_id": f.factor_id,
            "label": f.label,
            "change": f.change,
            "clinical_role": f.clinical_role,
        }
        for f in factors
        if f.change in {"new", "worsening", "improving", "resolved"}
    ]

    persisted_history_meta = None
    if patient_id:
        persisted_history_meta = get_opioid_trajectory_history(patient_id)

    return {
        "feature_name": "OpenRx Opioid Safety Trajectory",
        "assessment": assessment_dict,
        "trajectory_history": full_history,
        "what_changed": what_changed,
        "predictor": predictor_payload,
        "ml_feature_snapshot": {
            "feature_version": ml_snapshot.get("feature_version"),
            "prediction_date": ml_snapshot.get("prediction_date"),
            "observation_start": ml_snapshot.get("observation_start"),
            "observation_end": ml_snapshot.get("observation_end"),
            "mme_status": ml_snapshot.get("mme_status"),
            "pain_trend": ml_snapshot.get("pain_trend"),
            "functional_trend": ml_snapshot.get("functional_trend"),
            "leakage_filter_applied": ml_snapshot.get("leakage_filter_applied"),
            # Full research row is persisted separately; clinical report keeps a summary.
        },
        "pain_function": features.get("pain_function") or {},
        "persistence": {
            "enabled": bool(persist and patient_id),
            "created": bool((persistence_result or {}).get("created")),
            "record_id": ((persistence_result or {}).get("assessment_record") or {}).get("id"),
            "insufficient_longitudinal_history": bool(
                (persisted_history_meta or {}).get("insufficient_longitudinal_history", True)
            ),
            "persisted_count": int((persisted_history_meta or {}).get("count") or 0),
        },
        "display": {
            "state_label": _state_label(trajectory),
            "direction_label": _direction_label(direction),
            "disclaimer": (
                "This finding summarizes opioid-related safety trajectory signals for clinical "
                "review. It does not diagnose opioid use disorder or misuse."
            ),
        },
        "llm_boundary": {
            "may_explain_structured_finding_only": True,
            "may_change_trajectory_state": False,
            "may_diagnose_oud": False,
            "may_recommend_abrupt_discontinuation": False,
        },
    }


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


def _class_hint_from_medications(medications: list[Any]) -> tuple[bool | None, bool | None]:
    """Detect opioid/benzo from normalized rxclass/ingredients when present; else unknown."""
    opioid = False
    benzo = False
    saw_structured = False
    for med in medications:
        if isinstance(med, str):
            continue
        if not isinstance(med, dict):
            continue
        classes = " ".join(
            str(item).lower()
            for item in (
                list(med.get("rxclass_names") or [])
                + list(med.get("related_concepts") or [])
                + list(med.get("classes") or [])
            )
        )
        ingredients = " ".join(
            str(item).lower()
            for item in (med.get("ingredients") or med.get("ingredient_names") or [])
        )
        label = str(med.get("generic_name") or med.get("raw_name") or med.get("name") or "").lower()
        blob = f"{classes} {ingredients} {label}"
        if med.get("rxcui") or classes or ingredients:
            saw_structured = True
        if "opioid" in blob or any(
            tok in blob
            for tok in (
                "oxycodone",
                "hydrocodone",
                "morphine",
                "fentanyl",
                "tramadol",
                "codeine",
                "hydromorphone",
                "oxymorphone",
                "methadone",
            )
        ):
            opioid = True
        if "benzodiazepine" in blob or "benzo" in classes or any(
            tok in blob for tok in ("alprazolam", "lorazepam", "diazepam", "clonazepam", "temazepam")
        ):
            benzo = True
    if opioid or benzo:
        return (True if opioid else (False if saw_structured else None), True if benzo else (False if saw_structured else None))
    if saw_structured:
        return False, False
    return None, None


def build_trajectory_from_patient_context(
    *,
    patient: dict[str, Any] | None,
    substance_report: dict[str, Any] | None = None,
    prior_assessments: list[dict[str, Any]] | None = None,
    persist: bool | None = None,
) -> dict[str, Any]:
    """Convenience wrapper used by report assembly.

    Persists when a durable patient_id is present unless explicitly disabled.
    """
    patient = patient or {}
    substance_report = substance_report or {}
    observations_raw = patient.get("opioid_trajectory_observations") or []
    if not isinstance(observations_raw, list):
        observations_raw = []
    observations = [item for item in observations_raw if isinstance(item, dict)]
    medications_raw = patient.get("medications") or []
    medications = list(medications_raw) if isinstance(medications_raw, list) else []

    findings = [
        item
        for item in (substance_report.get("findings") or [])
        if isinstance(item, dict)
    ]
    naloxone = any(
        "naloxone" in str(f.get("headline") or "").lower()
        or "naloxone" in str((f.get("extra") or {}).get("criterion_id") or "").lower()
        or str((f.get("extra") or {}).get("criterion_id") or "")
        == "crit_production_opioid_naloxone_consider_v3"
        for f in findings
    )
    finding_benzo = any(
        "benzo" in str(f.get("headline") or "").lower()
        or "cns" in str(f.get("headline") or "").lower()
        or str((f.get("extra") or {}).get("criterion_id") or "")
        == "crit_production_concurrent_cns_depressant_v3"
        for f in findings
    )

    opioid_hint, benzo_hint = _class_hint_from_medications(medications)
    if finding_benzo:
        benzo_hint = True

    # Prefer explicit observation medication lists when present.
    if observations:
        last = observations[-1] if isinstance(observations[-1], dict) else {}
        if last.get("opioid_medications"):
            opioid_hint = True
        if last.get("benzodiazepine_medications"):
            benzo_hint = True

    screening = substance_report.get("screening")
    if not isinstance(screening, dict):
        screening = {}
    taps_status = screening.get("status") or patient.get("taps_status")
    screening_results = [
        item
        for item in (substance_report.get("screening_results") or [])
        if isinstance(item, dict)
    ]
    if screening_results and not taps_status:
        taps_status = str(screening_results[0].get("status") or "available")

    patient_id = str(patient.get("id") or patient.get("patient_id") or "") or None
    should_persist = persist if persist is not None else bool(patient_id)

    return assess_opioid_safety_trajectory(
        patient_id=patient_id,
        as_of_date=patient.get("as_of_date"),
        observations=observations,
        current_medications=[m for m in medications if isinstance(m, dict)],
        opioid_active_hint=opioid_hint,
        benzo_active_hint=benzo_hint,
        naloxone_consideration=True if naloxone else None,
        taps_status=taps_status,
        prior_assessments=prior_assessments or list(patient.get("opioid_trajectory_history") or []),
        evidence_version=(
            str(substance_report.get("snapshot_id") or "")
            or str((substance_report.get("metadata") or {}).get("snapshot_id") or "")
            or None
        ),
        persist=should_persist,
        load_persisted_history=bool(patient_id),
        source_context={
            "producer": "substance_related_risk_report",
            "clinician_review_id": patient.get("clinician_review_id"),
        },
    )
