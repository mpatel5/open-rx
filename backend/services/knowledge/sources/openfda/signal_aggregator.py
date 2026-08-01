"""Aggregate openFDA drug events into research-only safety signals."""

from __future__ import annotations

import hashlib
from typing import Any

from backend.services.knowledge.sources.models import SafetySignal

DEFAULT_LIMITATIONS = [
    "spontaneous_reporting",
    "cannot_establish_causation",
    "duplicate_and_reporting_bias_possible",
]


def _stable_signal_id(query_definition: dict[str, Any]) -> str:
    digest = hashlib.sha256(
        repr(sorted(query_definition.items())).encode("utf-8"),
    ).hexdigest()
    return f"sig_openfda_event_{digest[:16]}"


def aggregate_event_signals(
    normalized_events: list[dict[str, Any]],
    *,
    query_definition: dict[str, Any],
) -> list[SafetySignal]:
    if not normalized_events:
        return []
    serious_count = sum(1 for event in normalized_events if str(event.get("serious")) in {"1", "2", "true", "True"})
    primary_refs: set[str] = set()
    co_exposure_refs: set[str] = set()
    reaction_refs: set[str] = set()
    dates: list[str] = []
    for event in normalized_events:
        if event.get("report_date"):
            dates.append(str(event["report_date"]))
        drugs = event.get("reported_drugs") or []
        for index, drug in enumerate(drugs):
            label = drug.get("active_substance") or drug.get("medicinal_product")
            if not label:
                continue
            if index == 0:
                primary_refs.add(str(label))
            else:
                co_exposure_refs.add(str(label))
        for reaction in event.get("reported_reactions") or []:
            reaction_refs.add(str(reaction))
    sorted_dates = sorted(dates)
    return [
        SafetySignal(
            signal_id=_stable_signal_id(query_definition),
            source_type="openfda_drug_event",
            primary_exposure_refs=sorted(primary_refs),
            co_exposure_refs=sorted(co_exposure_refs),
            reaction_concept_refs=sorted(reaction_refs),
            report_count=len(normalized_events),
            serious_report_count=serious_count,
            date_range={
                "start": sorted_dates[0] if sorted_dates else None,
                "end": sorted_dates[-1] if sorted_dates else None,
            },
            query_definition=query_definition,
            limitations=list(DEFAULT_LIMITATIONS),
            status="research_only",
            eligible_for_runtime_detection=False,
        )
    ]
