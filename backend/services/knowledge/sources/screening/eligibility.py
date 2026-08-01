"""Governed screening instrument availability checks."""

from __future__ import annotations

from typing import Any

from backend.services.knowledge.snapshot import KnowledgeSnapshot
from backend.services.knowledge.sources.models import ScreeningInstrument

USABLE_LICENSE_STATUSES = frozenset({"verified", "approved", "public_domain_verified"})


def _record_value(record: dict[str, Any] | ScreeningInstrument, key: str, governance_key: str | None = None) -> Any:
    if isinstance(record, ScreeningInstrument):
        return getattr(record, key, None)
    governance = record.get("governance") or {}
    if governance_key and governance.get(governance_key) is not None:
        return governance.get(governance_key)
    return record.get(key) if record.get(key) is not None else governance.get(key)


def assess_instrument_availability(
    instrument: dict[str, Any] | ScreeningInstrument,
    *,
    snapshot: KnowledgeSnapshot | None,
) -> dict[str, Any]:
    instrument_id = str(_record_value(instrument, "instrument_id") or "")
    active = bool(_record_value(instrument, "active"))
    license_status = str(_record_value(instrument, "license_status") or "pending_review")
    clinical_validation_status = str(
        _record_value(instrument, "clinical_validation_status") or "pending"
    )
    implementation_status = str(
        _record_value(instrument, "implementation_status") or "metadata_only"
    )
    content_status = str(_record_value(instrument, "content_status") or "withheld")
    content_available = content_status == "available" and implementation_status == "full"
    questions = (
        instrument.questions
        if isinstance(instrument, ScreeningInstrument)
        else list(instrument.get("questions") or [])
    )
    snapshot_active = bool(snapshot and snapshot.is_active)
    snapshot_id = snapshot.snapshot_id if snapshot else None

    blockers: list[str] = []
    if not active:
        blockers.append("instrument_inactive")
    if not content_available:
        blockers.append("content_unavailable")
    if license_status not in USABLE_LICENSE_STATUSES:
        blockers.append("license_not_permitted")
    if clinical_validation_status != "approved":
        blockers.append("clinical_validation_pending")
    if not questions:
        blockers.append("instrument_content_missing")
    if snapshot is not None and not snapshot_active:
        blockers.append("snapshot_inactive")

    available = not blockers
    return {
        "instrument_id": instrument_id,
        "available": available,
        "optional_screening_available": available,
        "status": "available" if available else "unavailable",
        "blockers": blockers,
        "license_status": license_status,
        "clinical_validation_status": clinical_validation_status,
        "implementation_status": implementation_status,
        "content_status": content_status,
        "content_available": content_available,
        "snapshot_id": snapshot_id,
        "snapshot_active": snapshot_active,
    }
