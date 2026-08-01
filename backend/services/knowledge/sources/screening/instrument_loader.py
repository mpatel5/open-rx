"""Load governed screening instruments from snapshots and registry."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.services.knowledge.snapshot import KnowledgeSnapshot, active_knowledge_snapshot
from backend.services.knowledge.sources.models import ScreeningInstrument
from backend.services.knowledge.sources.screening.registry import (
    ScreeningInstrumentRegistry,
    _instrument_from_dict,
)


def instrument_record_from_snapshot(
    snapshot: KnowledgeSnapshot | None,
    instrument_id: str,
) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    for record in snapshot.screening_instruments:
        record_id = str(record.get("instrument_id") or record.get("id") or "")
        if record_id == instrument_id:
            return dict(record)
    return None


def load_governed_instrument(
    instrument_id: str,
    *,
    snapshot: KnowledgeSnapshot | None = None,
    registry_root: Path | None = None,
) -> ScreeningInstrument | None:
    snapshot = snapshot or active_knowledge_snapshot()
    record = instrument_record_from_snapshot(snapshot, instrument_id)
    if record is not None:
        return _instrument_from_dict(record)
    return ScreeningInstrumentRegistry(root=registry_root).load(instrument_id)


def load_governed_instrument_record(
    instrument_id: str,
    *,
    snapshot: KnowledgeSnapshot | None = None,
    registry_root: Path | None = None,
) -> dict[str, Any] | None:
    snapshot = snapshot or active_knowledge_snapshot()
    record = instrument_record_from_snapshot(snapshot, instrument_id)
    if record is not None:
        return record
    instrument = ScreeningInstrumentRegistry(root=registry_root).load(instrument_id)
    if instrument is None:
        return None
    return instrument.to_dict() if hasattr(instrument, "to_dict") else {
        "instrument_id": instrument.instrument_id,
        "version": instrument.version,
        "title": instrument.title,
        "active": instrument.active,
        "license_status": instrument.license_status,
        "questions": instrument.questions,
        "branching_rules": instrument.branching_rules,
        "scoring_rules": instrument.scoring_rules,
        "interpretation_rules": instrument.interpretation_rules,
        "presentation": instrument.presentation,
        "source_refs": instrument.source_refs,
        "emits_diagnosis": instrument.emits_diagnosis,
        "clinical_validation_status": getattr(instrument, "clinical_validation_status", None),
        "implementation_status": getattr(instrument, "implementation_status", None),
        "content_status": getattr(instrument, "content_status", None),
        "official_source_url": instrument.official_source_url,
    }
