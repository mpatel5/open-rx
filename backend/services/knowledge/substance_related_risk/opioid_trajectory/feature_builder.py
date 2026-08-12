"""Build OpioidTrajectoryFeatures from longitudinal observations.

Missing values stay unknown — never coerced to negative findings or zero MME.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.mme import calculate_mme
from backend.services.knowledge.substance_related_risk.opioid_trajectory.models import (
    FEATURE_VERSION,
    OpioidObservation,
    OpioidTrajectoryFeatures,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.pain_function import (
    build_pain_function_features,
)


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text[:10] if fmt.startswith("%Y") else text, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _med_names(meds: list[dict[str, Any]] | list[str]) -> list[str]:
    names: list[str] = []
    for med in meds or []:
        if isinstance(med, str):
            if med.strip():
                names.append(med.strip())
            continue
        if not isinstance(med, dict):
            continue
        name = (
            med.get("display_name")
            or med.get("name")
            or med.get("medication")
            or med.get("drug_name")
            or ""
        )
        if str(name).strip():
            names.append(str(name).strip())
    return names


def _observation_from_mapping(
    raw: dict[str, Any] | OpioidObservation | Any,
) -> OpioidObservation | None:
    if isinstance(raw, OpioidObservation):
        return raw
    if not isinstance(raw, dict):
        return None
    return OpioidObservation(
        observation_date=raw.get("observation_date") or raw.get("date"),
        medications=list(raw.get("medications") or []),
        opioid_medications=list(raw.get("opioid_medications") or []),
        benzodiazepine_medications=list(raw.get("benzodiazepine_medications") or []),
        other_cns_depressant_medications=list(raw.get("other_cns_depressant_medications") or []),
        pain_score=raw.get("pain_score"),
        pain_scale=raw.get("pain_scale"),
        pain_diagnosis=raw.get("pain_diagnosis"),
        pain_location=raw.get("pain_location"),
        pain_duration=raw.get("pain_duration"),
        functional_status=raw.get("functional_status"),
        functional_score=raw.get("functional_score"),
        functional_scale=raw.get("functional_scale"),
        functional_goal=raw.get("functional_goal"),
        functional_goal_status=raw.get("functional_goal_status"),
        treatment_response=raw.get("treatment_response"),
        treatment_benefit_status=raw.get("treatment_benefit_status"),
        patient_reported_improvement=raw.get("patient_reported_improvement"),
        diagnoses=list(raw.get("diagnoses") or []),
        prior_overdose=raw.get("prior_overdose"),
        prior_opioid_adverse_event=raw.get("prior_opioid_adverse_event"),
        prior_oud=raw.get("prior_oud"),
        substance_use_history_status=raw.get("substance_use_history_status"),
        taps_status=raw.get("taps_status"),
        taps_result=raw.get("taps_result"),
        naloxone_status=raw.get("naloxone_status"),
        specialist_involvement=list(raw.get("specialist_involvement") or []),
        non_opioid_therapy=list(raw.get("non_opioid_therapy") or []),
        non_opioid_medications=list(raw.get("non_opioid_medications") or []),
        physical_therapy=raw.get("physical_therapy"),
        procedures=list(raw.get("procedures") or []),
        imaging_labs=raw.get("imaging_labs"),
        source=raw.get("source"),
        opioid_dose=raw.get("opioid_dose"),
        opioid_frequency=raw.get("opioid_frequency"),
        prescription_date=raw.get("prescription_date"),
        refill_date=raw.get("refill_date"),
        prescriber=raw.get("prescriber"),
        pharmacy=raw.get("pharmacy"),
        extra=dict(raw.get("extra") or {}),
    )


def _latest_true(observations: list[OpioidObservation], attr: str) -> bool | None:
    seen_false = False
    for obs in reversed(observations):
        value = getattr(obs, attr)
        if value is True:
            return True
        if value is False:
            seen_false = True
    if seen_false:
        return False
    return None


def build_opioid_trajectory_features(
    *,
    patient_id: str | None,
    as_of_date: str | None,
    observations: list[dict[str, Any] | OpioidObservation] | None,
    current_medications: list[dict[str, Any]] | None = None,
    opioid_active_hint: bool | None = None,
    benzo_active_hint: bool | None = None,
    naloxone_consideration: bool | None = None,
    taps_status: str | None = None,
    taps_result: dict[str, Any] | None = None,
) -> OpioidTrajectoryFeatures:
    obs_list = [
        obs
        for obs in (_observation_from_mapping(item) for item in (observations or []))
        if obs is not None
    ]
    dated = [obs for obs in obs_list if _parse_date(obs.observation_date)]
    dated.sort(key=lambda o: _parse_date(o.observation_date) or date.min)

    latest = dated[-1] if dated else (obs_list[-1] if obs_list else None)
    previous = dated[-2] if len(dated) >= 2 else None

    opioid_names: list[str] = []
    benzo_names: list[str] = []
    if latest:
        opioid_names = _med_names(latest.opioid_medications)
        benzo_names = _med_names(latest.benzodiazepine_medications)
    if current_medications and not opioid_names and opioid_active_hint:
        # Current meds may already be classified upstream; keep names only if tagged.
        for med in current_medications:
            if not isinstance(med, dict):
                continue
            classes = {str(c).lower() for c in (med.get("classes") or med.get("rxclass") or [])}
            name = med.get("display_name") or med.get("name") or ""
            if "opioid" in " ".join(classes) or med.get("is_opioid"):
                if name:
                    opioid_names.append(str(name))
            if "benzo" in " ".join(classes) or med.get("is_benzodiazepine"):
                if name:
                    benzo_names.append(str(name))

    opioid_active = bool(opioid_names) or bool(opioid_active_hint)
    if opioid_active_hint is False and not opioid_names:
        opioid_active = False
    if not obs_list and opioid_active_hint is None and not opioid_names:
        opioid_active = None

    benzo_active = bool(benzo_names) or bool(benzo_active_hint)
    overlap_active: bool | None
    if opioid_active and benzo_active:
        overlap_active = True
    elif opioid_active is False or benzo_active is False:
        overlap_active = False if opioid_active else None
    else:
        overlap_active = None

    other_cns: bool | None = None
    if latest and latest.other_cns_depressant_medications:
        other_cns = True
    elif latest is not None:
        other_cns = False if latest.other_cns_depressant_medications == [] else None

    # Pain & function longitudinal features (missing stays unknown).
    pf = build_pain_function_features(
        patient_id=patient_id,
        as_of_date=as_of_date,
        observations=[obs.to_dict() for obs in obs_list],
    )
    pf_dict = pf.to_dict()

    mme = calculate_mme(medications=current_medications)

    missing: list[str] = []
    if opioid_active:
        if len(dated) < 2:
            missing.append("longitudinal_history")
        if latest and latest.opioid_dose in (None, ""):
            missing.append("opioid_dose")
        for key in pf.missing:
            if key not in missing:
                missing.append(key)
        if mme.get("status") == "unavailable":
            missing.append("mme")
        if latest and latest.prescriber in (None, ""):
            missing.append("prescriber")
        if latest and latest.pharmacy in (None, ""):
            missing.append("pharmacy")
        if _latest_true(obs_list, "prior_overdose") is None:
            missing.append("prior_overdose_history")
        if _latest_true(obs_list, "prior_oud") is None:
            missing.append("prior_oud_history")
        if (latest.substance_use_history_status if latest else None) in (None, "unknown"):
            missing.append("substance_use_history")

    if not opioid_active:
        completeness = "insufficient" if opioid_active is None else "sufficient"
        if opioid_active is False:
            missing = []
            completeness = "sufficient"
    elif not missing:
        completeness = "sufficient"
    elif "longitudinal_history" in missing or len(missing) >= 5:
        completeness = "insufficient"
    else:
        completeness = "partial"

    # Prescription / exposure day counts require fill history — leave unknown.
    return OpioidTrajectoryFeatures(
        patient_id=patient_id,
        as_of_date=as_of_date,
        opioid_active=opioid_active,
        observation_count=len(obs_list),
        dated_observation_count=len(dated),
        current_mme=mme.get("current_mme"),
        mme_status=str(mme.get("status") or "unavailable"),
        benzodiazepine_overlap_active=overlap_active,
        other_cns_depressant_overlap=other_cns,
        pain_score_current=pf.pain_score_current,
        pain_score_previous=pf.pain_score_prior,
        pain_score_change=pf.pain_change,
        pain_trend=pf.pain_trend,
        functional_status_current=pf.functional_status_current,
        functional_status_previous=pf.functional_status_prior,
        functional_trend=pf.functional_trend,
        functional_improvement=pf.functional_improvement,
        functional_goal=pf.functional_goal,
        functional_goal_status=pf.functional_goal_status,
        treatment_benefit_status=pf.treatment_benefit_status,
        opioid_exposure_direction=pf.opioid_exposure_direction,
        pain_function=pf_dict,
        prior_overdose=_latest_true(obs_list, "prior_overdose"),
        prior_opioid_adverse_event=_latest_true(obs_list, "prior_opioid_adverse_event"),
        prior_oud=_latest_true(obs_list, "prior_oud"),
        substance_use_history_status=(
            latest.substance_use_history_status if latest else None
        ),
        taps_status=taps_status or (latest.taps_status if latest else None),
        taps_result=taps_result or (latest.taps_result if latest else None),
        naloxone_consideration=naloxone_consideration,
        pain_diagnosis=pf.pain_diagnosis or (latest.pain_diagnosis if latest else None),
        pain_duration=pf.pain_duration,
        current_opioid_medications=opioid_names,
        current_benzodiazepine_medications=benzo_names,
        data_completeness=completeness,
        missing=missing,
        feature_version=FEATURE_VERSION,
    )
