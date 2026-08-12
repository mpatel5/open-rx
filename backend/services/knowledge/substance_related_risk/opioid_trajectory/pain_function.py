"""Pain & Function longitudinal tracking for Opioid Safety Trajectory.

Feeds OST — not a separate Clinical Intelligence family.
Missing data stays unknown. Trends are descriptive unless governed.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from backend.services.knowledge.substance_related_risk.opioid_trajectory.windows import (
    parse_iso_date,
)

PAIN_FUNCTION_FEATURE_VERSION = "opioid_pain_function_features_v1"

TREND_STATES = (
    "improving",
    "stable",
    "worsening",
    "insufficient_history",
    "unavailable",
)

TREATMENT_BENEFIT_STATES = (
    "improving",
    "partial_benefit",
    "stable",
    "no_documented_improvement",
    "worsening",
    "unknown",
)

GOAL_STATUSES = (
    "achieved",
    "partially_achieved",
    "not_achieved",
    "unknown",
)

_IMPROVING_FUNCTION_TOKENS = frozenset(
    {"improved", "improving", "better", "some_improvement", "partial_improvement"}
)
_WORSENING_FUNCTION_TOKENS = frozenset(
    {"worse", "worsening", "declining", "deteriorating", "limited", "no_improvement", "unchanged"}
)
_STABLE_FUNCTION_TOKENS = frozenset({"stable", "unchanged", "same"})

_TREATMENT_MAP = {
    "improving": "improving",
    "improved": "improving",
    "better": "improving",
    "partial": "partial_benefit",
    "partial_benefit": "partial_benefit",
    "some_benefit": "partial_benefit",
    "stable": "stable",
    "unchanged": "stable",
    "no_documented_improvement": "no_documented_improvement",
    "pain not improved": "no_documented_improvement",
    "not improved": "no_documented_improvement",
    "no improvement": "no_documented_improvement",
    "worsening": "worsening",
    "worse": "worsening",
}


@dataclass
class PainFunctionFeatures:
    """Derived pain/function longitudinal features (clinical + research)."""

    patient_id: str | None
    as_of_date: str | None

    pain_score_current: float | None = None
    pain_score_prior: float | None = None
    pain_change: float | None = None  # descriptive numeric delta only
    pain_trend: str = "unavailable"  # TREND_STATES
    pain_scale: str | None = None
    pain_location: str | None = None
    pain_diagnosis: str | None = None
    pain_duration: str | None = None
    pain_data_completeness: str = "insufficient"  # sufficient | partial | insufficient

    functional_status_current: str | None = None
    functional_status_prior: str | None = None
    functional_score_current: float | None = None
    functional_score_prior: float | None = None
    functional_trend: str = "unavailable"
    functional_improvement: bool | None = None  # only when explicitly inferable
    functional_goal: str | None = None
    functional_goal_present: bool | None = None
    functional_goal_status: str | None = None  # GOAL_STATUSES or None
    function_data_completeness: str = "insufficient"

    treatment_benefit_status: str = "unknown"
    patient_reported_improvement: bool | None = None

    non_opioid_therapy_present: bool | None = None
    non_opioid_therapies: list[str] = field(default_factory=list)
    physical_therapy_present: bool | None = None
    procedure_history_present: bool | None = None
    procedures: list[str] = field(default_factory=list)
    specialist_involvement_present: bool | None = None
    specialists: list[str] = field(default_factory=list)

    opioid_exposure_direction: str = "unavailable"  # increasing | stable | insufficient_history | unavailable
    combined_pattern: dict[str, Any] = field(default_factory=dict)

    feature_version: str = PAIN_FUNCTION_FEATURE_VERSION
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _dated_sorted(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    dated: list[tuple[Any, dict[str, Any]]] = []
    for obs in observations or []:
        if not isinstance(obs, dict):
            continue
        parsed = parse_iso_date(obs.get("observation_date") or obs.get("date"))
        if parsed is None:
            continue
        dated.append((parsed, obs))
    dated.sort(key=lambda item: item[0])
    return [item[1] for item in dated]


def _numeric_trend(current: float | None, prior: float | None, *, higher_is_worse: bool) -> tuple[str, float | None]:
    if current is None and prior is None:
        return "unavailable", None
    if current is None or prior is None:
        return "insufficient_history", None
    delta = float(current) - float(prior)
    if delta == 0:
        return "stable", delta
    if higher_is_worse:
        return ("worsening" if delta > 0 else "improving"), delta
    return ("improving" if delta > 0 else "worsening"), delta


def _status_trend(current: str | None, prior: str | None) -> tuple[str, bool | None]:
    if not current and not prior:
        return "unavailable", None
    if not current or not prior:
        return "insufficient_history", None
    curr = current.strip().lower()
    prev = prior.strip().lower()
    if curr == prev:
        if curr in _WORSENING_FUNCTION_TOKENS and curr in {"no_improvement", "unchanged", "limited"}:
            # Explicit stagnant documentation — descriptive stable/no improvement, not invented.
            return "stable", False
        return "stable", None if curr not in _IMPROVING_FUNCTION_TOKENS else True
    if curr in _IMPROVING_FUNCTION_TOKENS or prev in _WORSENING_FUNCTION_TOKENS:
        if curr in _IMPROVING_FUNCTION_TOKENS:
            return "improving", True
    if curr in _WORSENING_FUNCTION_TOKENS:
        return "worsening", False
    if curr in _STABLE_FUNCTION_TOKENS:
        return "stable", False if prev in _IMPROVING_FUNCTION_TOKENS else None
    # Different undocumented tokens — do not invent direction.
    return "insufficient_history", None


def _map_treatment_benefit(raw: str | None) -> str:
    if raw is None or str(raw).strip() == "":
        return "unknown"
    key = str(raw).strip().lower()
    if key in _TREATMENT_MAP:
        return _TREATMENT_MAP[key]
    for needle, mapped in _TREATMENT_MAP.items():
        if needle in key:
            return mapped
    return "unknown"


def _collect_unique(values: list[Any]) -> list[str]:
    seen: list[str] = []
    for value in values:
        text = str(value).strip()
        if text and text not in seen:
            seen.append(text)
    return seen


def detect_opioid_exposure_direction(observations: list[dict[str, Any]]) -> str:
    """Descriptive exposure direction without MME.

    increasing: >=3 dated observations with opioid medications present
    stable: exactly 2 dated opioid observations
    otherwise insufficient_history / unavailable
    """
    dated = _dated_sorted(observations)
    opioid_dated = [
        obs
        for obs in dated
        if obs.get("opioid_medications")
        or obs.get("opioid_active") is True
    ]
    if not opioid_dated:
        return "unavailable"
    if len(opioid_dated) >= 3:
        return "increasing"
    if len(opioid_dated) == 2:
        return "stable"
    return "insufficient_history"


def build_combined_pattern(
    *,
    opioid_exposure_direction: str,
    pain_trend: str,
    functional_trend: str,
) -> dict[str, Any]:
    """Structured combined pattern — wording only when data supports each part."""
    opioid_increasing = opioid_exposure_direction == "increasing"
    pain_not_improving = pain_trend in {"stable", "worsening"}
    function_not_improving = functional_trend in {"stable", "worsening"}
    pain_improving = pain_trend == "improving"
    function_improving = functional_trend == "improving"
    pain_unknown = pain_trend in {"unavailable", "insufficient_history"}
    function_unknown = functional_trend in {"unavailable", "insufficient_history"}

    parts_present = {
        "opioid_exposure_increasing": opioid_increasing,
        "pain_not_improving": pain_not_improving if not pain_unknown else None,
        "function_not_improving": function_not_improving if not function_unknown else None,
        "pain_improving": pain_improving if not pain_unknown else None,
        "function_improving": function_improving if not function_unknown else None,
    }

    if opioid_increasing and pain_not_improving and function_not_improving:
        wording = (
            "Opioid exposure has increased while documented pain and functional status "
            "have not meaningfully improved."
        )
        pattern_id = "opioid_up_pain_function_not_improving"
    elif opioid_increasing and pain_not_improving and function_unknown:
        wording = (
            "Opioid exposure has increased while documented pain has not improved. "
            "Functional-response data are unavailable."
        )
        pattern_id = "opioid_up_pain_not_improving_function_unknown"
    elif opioid_increasing and function_not_improving and pain_unknown:
        wording = (
            "Opioid exposure has increased while documented functional status has not improved. "
            "Pain-response data are unavailable."
        )
        pattern_id = "opioid_up_function_not_improving_pain_unknown"
    elif opioid_increasing and pain_improving and function_improving:
        wording = (
            "Opioid exposure has increased while documented pain and functional status "
            "appear to be improving."
        )
        pattern_id = "opioid_up_pain_function_improving"
    elif opioid_increasing and pain_not_improving:
        wording = "Opioid exposure has increased while documented pain has not improved."
        pattern_id = "opioid_up_pain_not_improving"
    elif opioid_increasing and function_not_improving:
        wording = (
            "Opioid exposure has increased while documented functional status has not improved."
        )
        pattern_id = "opioid_up_function_not_improving"
    else:
        wording = None
        pattern_id = None

    return {
        "pattern_id": pattern_id,
        "clinician_wording": wording,
        "parts": parts_present,
        "clinical_role": "observational_only",
        "note": (
            "Descriptive combined pattern only. Does not independently escalate trajectory "
            "state and does not diagnose OUD or failed therapy."
        ),
    }


def build_pain_function_features(
    *,
    patient_id: str | None,
    as_of_date: str | None,
    observations: list[dict[str, Any]] | None,
) -> PainFunctionFeatures:
    dated = _dated_sorted(list(observations or []))
    latest = dated[-1] if dated else None
    previous = dated[-2] if len(dated) >= 2 else None

    pain_current = latest.get("pain_score") if latest else None
    pain_prior = previous.get("pain_score") if previous else None
    if pain_current is not None:
        pain_current = float(pain_current)
    if pain_prior is not None:
        pain_prior = float(pain_prior)
    pain_trend, pain_change = _numeric_trend(pain_current, pain_prior, higher_is_worse=True)

    func_current = (latest.get("functional_status") if latest else None) or None
    func_prior = (previous.get("functional_status") if previous else None) or None
    func_score_current = latest.get("functional_score") if latest else None
    func_score_prior = previous.get("functional_score") if previous else None
    if func_score_current is not None:
        func_score_current = float(func_score_current)
    if func_score_prior is not None:
        func_score_prior = float(func_score_prior)

    if func_score_current is not None or func_score_prior is not None:
        functional_trend, _ = _numeric_trend(
            func_score_current, func_score_prior, higher_is_worse=False
        )
        functional_improvement = (
            True
            if functional_trend == "improving"
            else False
            if functional_trend == "worsening"
            else None
            if functional_trend in {"unavailable", "insufficient_history"}
            else False
            if functional_trend == "stable"
            else None
        )
    else:
        functional_trend, functional_improvement = _status_trend(func_current, func_prior)

    goal = None
    goal_status = None
    for obs in reversed(dated):
        if obs.get("functional_goal"):
            goal = str(obs.get("functional_goal"))
            raw_status = obs.get("functional_goal_status")
            if raw_status in GOAL_STATUSES:
                goal_status = raw_status
            elif raw_status:
                goal_status = "unknown"
            else:
                goal_status = "unknown"
            break
    goal_present = True if goal else (False if dated else None)

    treatment_raw = None
    if latest:
        treatment_raw = latest.get("treatment_benefit_status") or latest.get("treatment_response")
    treatment_benefit = _map_treatment_benefit(
        str(treatment_raw) if treatment_raw is not None else None
    )

    patient_reported = None
    if latest and latest.get("patient_reported_improvement") is not None:
        patient_reported = bool(latest.get("patient_reported_improvement"))

    therapies: list[str] = []
    procedures: list[str] = []
    specialists: list[str] = []
    pt_seen: bool | None = None
    for obs in dated:
        therapies.extend(list(obs.get("non_opioid_therapy") or obs.get("non_opioid_medications") or []))
        procedures.extend(list(obs.get("procedures") or []))
        specialists.extend(list(obs.get("specialist_involvement") or []))
        if obs.get("physical_therapy") is True:
            pt_seen = True
        elif obs.get("physical_therapy") is False and pt_seen is None:
            pt_seen = False

    therapies = _collect_unique(therapies)
    procedures = _collect_unique(procedures)
    specialists = _collect_unique(specialists)

    opioid_direction = detect_opioid_exposure_direction(dated)
    combined = build_combined_pattern(
        opioid_exposure_direction=opioid_direction,
        pain_trend=pain_trend,
        functional_trend=functional_trend,
    )

    missing: list[str] = []
    if pain_current is None:
        missing.append("pain_score")
    if pain_trend in {"unavailable", "insufficient_history"}:
        missing.append("pain_trend")
    if not func_current and func_score_current is None:
        missing.append("functional_status")
    if functional_trend in {"unavailable", "insufficient_history"}:
        missing.append("functional_trend")
    if treatment_benefit == "unknown":
        missing.append("treatment_benefit")
    if goal_present is not True:
        missing.append("functional_goal")

    if "pain_score" in missing and "pain_trend" in missing:
        pain_completeness = "insufficient"
    elif missing and any(item.startswith("pain") for item in missing):
        pain_completeness = "partial"
    else:
        pain_completeness = "sufficient"

    function_keys = {"functional_status", "functional_trend", "functional_goal"}
    if function_keys <= set(missing):
        function_completeness = "insufficient"
    elif missing and any(item.startswith("functional") for item in missing):
        function_completeness = "partial"
    else:
        function_completeness = "sufficient"

    return PainFunctionFeatures(
        patient_id=patient_id,
        as_of_date=as_of_date,
        pain_score_current=pain_current,
        pain_score_prior=pain_prior,
        pain_change=pain_change,
        pain_trend=pain_trend,
        pain_scale=(latest.get("pain_scale") if latest else None),
        pain_location=(latest.get("pain_location") if latest else None),
        pain_diagnosis=(latest.get("pain_diagnosis") if latest else None),
        pain_duration=(latest.get("pain_duration") if latest else None),
        pain_data_completeness=pain_completeness,
        functional_status_current=func_current,
        functional_status_prior=func_prior,
        functional_score_current=func_score_current,
        functional_score_prior=func_score_prior,
        functional_trend=functional_trend,
        functional_improvement=functional_improvement,
        functional_goal=goal,
        functional_goal_present=goal_present,
        functional_goal_status=goal_status,
        function_data_completeness=function_completeness,
        treatment_benefit_status=treatment_benefit,
        patient_reported_improvement=patient_reported,
        non_opioid_therapy_present=True if therapies else (False if dated else None),
        non_opioid_therapies=therapies,
        physical_therapy_present=pt_seen,
        procedure_history_present=True if procedures else (False if dated else None),
        procedures=procedures,
        specialist_involvement_present=True if specialists else (False if dated else None),
        specialists=specialists,
        opioid_exposure_direction=opioid_direction,
        combined_pattern=combined,
        feature_version=PAIN_FUNCTION_FEATURE_VERSION,
        missing=missing,
    )
