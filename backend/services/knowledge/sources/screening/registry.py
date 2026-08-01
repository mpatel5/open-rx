"""Governed screening instrument registry."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.paths import PROJECT_ROOT
from backend.services.knowledge.sources.models import ScreeningInstrument

DEFAULT_INSTRUMENT_ROOT = PROJECT_ROOT / "knowledge" / "screening_instruments"


class ScreeningInstrumentRegistry:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or DEFAULT_INSTRUMENT_ROOT

    def load(self, instrument_id: str) -> ScreeningInstrument | None:
        for record in self.load_all():
            if record.instrument_id == instrument_id:
                return record
        return None

    def load_all(self) -> list[ScreeningInstrument]:
        instruments_dir = self.root / "instruments"
        if not instruments_dir.is_dir():
            return []
        records: list[ScreeningInstrument] = []
        for path in sorted(instruments_dir.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            records.append(_instrument_from_dict(payload))
        return records


def _instrument_from_dict(payload: dict[str, Any]) -> ScreeningInstrument:
    governance = payload.get("governance") or {}
    return ScreeningInstrument(
        instrument_id=str(payload.get("instrument_id") or payload.get("id") or ""),
        version=str(payload.get("version") or ""),
        title=str(payload.get("title") or ""),
        source_refs=list(payload.get("source_refs") or []),
        review_status=payload.get("review_status") or "needs_review",
        active=bool(payload.get("active")),
        license_status=str(payload.get("license_status") or governance.get("license_status") or "pending_review"),
        clinical_validation_status=payload.get("clinical_validation_status")
        or governance.get("clinical_validation_status"),
        implementation_status=payload.get("implementation_status")
        or governance.get("implementation_status"),
        content_status=payload.get("content_status") or governance.get("content_status"),
        population_expression=dict(payload.get("population_expression") or {}),
        questions=list(payload.get("questions") or []),
        branching_rules=list(payload.get("branching_rules") or []),
        scoring_rules=dict(payload.get("scoring_rules") or {}),
        interpretation_rules=list(payload.get("interpretation_rules") or []),
        emits_diagnosis=bool(payload.get("emits_diagnosis")),
        publisher=governance.get("publisher") or payload.get("publisher"),
        official_source_url=governance.get("official_source_url") or payload.get("official_source_url"),
        publication_date=governance.get("publication_date") or payload.get("publication_date"),
        source_hash=governance.get("source_hash") or payload.get("source_hash"),
        attribution_requirements=list(
            governance.get("attribution_requirements") or payload.get("attribution_requirements") or []
        ),
        attribution_required=bool(
            governance.get("attribution_required", payload.get("attribution_required", False))
        ),
        modification_policy=governance.get("modification_policy") or payload.get("modification_policy"),
        redistribution_policy=governance.get("redistribution_policy") or payload.get("redistribution_policy"),
        commercial_use_policy=governance.get("commercial_use_policy") or payload.get("commercial_use_policy"),
        public_domain_status=governance.get("public_domain_status") or payload.get("public_domain_status"),
        presentation=dict(payload.get("presentation") or {}),
        stages=list(payload.get("stages") or []),
    )
