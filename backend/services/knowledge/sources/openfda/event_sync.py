"""Synchronize openFDA drug events into research-only safety signals."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.services.knowledge.sources.artifact_store import store_artifact, utc_now_iso
from backend.services.knowledge.sources.models import SafetySignal, SourceArtifact
from backend.services.knowledge.sources.openfda.client import OpenFdaClient
from backend.services.knowledge.sources.openfda.config import OpenFdaConfig, openfda_config_from_env
from backend.services.knowledge.sources.openfda.event_parser import normalize_event_record
from backend.services.knowledge.sources.openfda.preflight import preflight_openfda_production_sync
from backend.services.knowledge.sources.openfda.signal_aggregator import aggregate_event_signals


@dataclass
class EventSyncState:
    last_skip: int = 0
    synced_record_count: int = 0
    updated_at: str | None = None


@dataclass
class EventSyncResult:
    artifacts: list[SourceArtifact] = field(default_factory=list)
    safety_signals: list[SafetySignal] = field(default_factory=list)
    normalized_events: list[dict[str, Any]] = field(default_factory=list)
    state: EventSyncState = field(default_factory=EventSyncState)


def _state_path(sync_root: Path) -> Path:
    return sync_root / "event" / "sync_state.json"


def load_event_sync_state(sync_root: Path) -> EventSyncState:
    path = _state_path(sync_root)
    if not path.exists():
        return EventSyncState()
    payload = json.loads(path.read_text(encoding="utf-8"))
    return EventSyncState(
        last_skip=int(payload.get("last_skip") or 0),
        synced_record_count=int(payload.get("synced_record_count") or 0),
        updated_at=payload.get("updated_at"),
    )


def save_event_sync_state(sync_root: Path, state: EventSyncState) -> None:
    path = _state_path(sync_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "last_skip": state.last_skip,
                "synced_record_count": state.synced_record_count,
                "updated_at": state.updated_at or utc_now_iso(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def sync_openfda_events(
    *,
    search: str | None = None,
    config: OpenFdaConfig | None = None,
    client: OpenFdaClient | None = None,
    max_pages: int | None = 1,
    resume: bool = True,
    require_api_key: bool = False,
) -> EventSyncResult:
    if require_api_key:
        preflight_openfda_production_sync(require_api_key=True)
    config = config or openfda_config_from_env()
    client = client or OpenFdaClient(config)
    sync_root = Path(config.sync_root)
    state = load_event_sync_state(sync_root) if resume else EventSyncState()
    result = EventSyncResult(state=state)
    query_definition = {"search": search or "", "endpoint": config.event_url}

    for page in client.paginate(
        config.event_url,
        search=search,
        limit=config.page_size,
        max_pages=max_pages,
    ):
        if page.skip < state.last_skip:
            continue
        for record in page.results:
            normalized = normalize_event_record(record)
            result.normalized_events.append(normalized)
            payload = json.dumps(record, sort_keys=True).encode("utf-8")
            case_id = normalized.get("case_identifier") or "unknown_case"
            artifact = store_artifact(
                source_id=f"openfda:event:{case_id}",
                source_type="openfda_drug_event",
                official_source_url=config.event_url,
                publisher="FDA openFDA",
                document_identifier=str(case_id),
                document_version=str(normalized.get("report_date") or "unknown"),
                media_type="application/json",
                payload=payload,
                license_metadata={"license": "openFDA terms of use"},
            )
            result.artifacts.append(artifact)
            state.synced_record_count += 1
        state.last_skip = page.skip + len(page.results)
        state.updated_at = utc_now_iso()

    result.safety_signals = aggregate_event_signals(
        result.normalized_events,
        query_definition=query_definition,
    )
    result.state = state
    save_event_sync_state(sync_root, state)
    return result
