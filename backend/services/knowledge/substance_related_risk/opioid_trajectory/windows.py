"""Observation / prediction window helpers and leakage filters.

Features for prediction_date=X must never use information after X.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Any

DEFAULT_OBSERVATION_WINDOW_DAYS = 365


def parse_iso_date(value: str | date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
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


@dataclass(frozen=True)
class ObservationWindow:
    """Inclusive observation period ending at prediction_date (no future leakage)."""

    observation_start: str
    observation_end: str
    prediction_date: str
    observation_window_days: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PredictionHorizon:
    """Future target horizon representation — no probability computed here."""

    outcome: str
    horizon_days: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SUPPORTED_OUTCOMES = (
    "incident_oud",
    "overdose",
    "persistent_opioid_use",
    "escalating_opioid_exposure",
    "unsafe_medication_combination",
)


def build_observation_window(
    prediction_date: str | date,
    *,
    observation_window_days: int = DEFAULT_OBSERVATION_WINDOW_DAYS,
    observation_start: str | date | None = None,
) -> ObservationWindow:
    pred = parse_iso_date(prediction_date)
    if pred is None:
        raise ValueError("prediction_date_required")
    if observation_start is not None:
        start = parse_iso_date(observation_start)
        if start is None:
            raise ValueError("invalid_observation_start")
    else:
        start = pred - timedelta(days=max(int(observation_window_days), 1) - 1)
    if start > pred:
        raise ValueError("observation_start_after_prediction_date")
    return ObservationWindow(
        observation_start=start.isoformat(),
        observation_end=pred.isoformat(),
        prediction_date=pred.isoformat(),
        observation_window_days=(pred - start).days + 1,
    )


def _event_date(record: dict[str, Any] | Any) -> date | None:
    if hasattr(record, "observation_date"):
        return parse_iso_date(getattr(record, "observation_date", None))
    if not isinstance(record, dict):
        return None
    for key in (
        "observation_date",
        "date",
        "event_date",
        "diagnosis_date",
        "completed_at",
        "prescription_date",
        "refill_date",
        "assessment_date",
        "outcome_date",
        "as_of_date",
    ):
        parsed = parse_iso_date(record.get(key))
        if parsed is not None:
            return parsed
    return None


def filter_records_on_or_before(
    records: list[Any] | None,
    *,
    as_of_date: str | date,
    undated_policy: str = "exclude",
) -> list[Any]:
    """Keep only records dated on or before as_of_date.

    undated_policy:
      - exclude: drop undated records (safe default for ML snapshots)
      - include: keep undated (clinical runtime may still use carefully)
    """
    cutoff = parse_iso_date(as_of_date)
    if cutoff is None:
        return list(records or [])
    kept: list[Any] = []
    for record in records or []:
        event = _event_date(record)
        if event is None:
            if undated_policy == "include":
                kept.append(record)
            continue
        if event <= cutoff:
            kept.append(record)
    return kept


def filter_observations_for_prediction(
    observations: list[dict[str, Any]] | None,
    *,
    prediction_date: str | date,
    observation_start: str | date | None = None,
) -> list[dict[str, Any]]:
    """Leakage-safe observation filter for a prediction date / window."""
    window = build_observation_window(
        prediction_date,
        observation_start=observation_start,
    )
    start = parse_iso_date(window.observation_start)
    end = parse_iso_date(window.prediction_date)
    assert start is not None and end is not None
    kept: list[dict[str, Any]] = []
    for raw in observations or []:
        if not isinstance(raw, dict):
            continue
        event = _event_date(raw)
        if event is None:
            continue
        if start <= event <= end:
            kept.append(raw)
    return kept


def assert_no_future_leakage(
    records: list[Any] | None,
    *,
    prediction_date: str | date,
) -> None:
    """Raise if any dated record is after prediction_date."""
    cutoff = parse_iso_date(prediction_date)
    if cutoff is None:
        raise ValueError("prediction_date_required")
    for record in records or []:
        event = _event_date(record)
        if event is not None and event > cutoff:
            raise ValueError(
                f"future_data_leakage: event_date={event.isoformat()} "
                f"prediction_date={cutoff.isoformat()}"
            )
