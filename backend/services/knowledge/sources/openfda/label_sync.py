"""Synchronize openFDA drug labels into immutable governed artifacts."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.services.knowledge.sources.artifact_store import content_hash_json, store_artifact, utc_now_iso
from backend.services.knowledge.sources.models import EvidenceRecord, SourceArtifact
from backend.services.knowledge.sources.openfda.client import OpenFdaClient
from backend.services.knowledge.sources.openfda.config import OpenFdaConfig, openfda_config_from_env
from backend.services.knowledge.sources.openfda.label_parser import (
    extract_label_sections,
    label_document_identifier,
    label_ingredient_names,
)
from backend.services.knowledge.sources.openfda.preflight import preflight_openfda_production_sync


@dataclass
class LabelSyncState:
    last_skip: int = 0
    synced_record_count: int = 0
    updated_at: str | None = None


@dataclass
class LabelSyncResult:
    artifacts: list[SourceArtifact] = field(default_factory=list)
    evidence_records: list[EvidenceRecord] = field(default_factory=list)
    state: LabelSyncState = field(default_factory=LabelSyncState)


def _state_path(sync_root: Path) -> Path:
    return sync_root / "label" / "sync_state.json"


def load_label_sync_state(sync_root: Path) -> LabelSyncState:
    path = _state_path(sync_root)
    if not path.exists():
        return LabelSyncState()
    payload = json.loads(path.read_text(encoding="utf-8"))
    return LabelSyncState(
        last_skip=int(payload.get("last_skip") or 0),
        synced_record_count=int(payload.get("synced_record_count") or 0),
        updated_at=payload.get("updated_at"),
    )


def save_label_sync_state(sync_root: Path, state: LabelSyncState) -> None:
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


def _section_to_evidence(
    *,
    section_name: str,
    passage: str,
    artifact: SourceArtifact,
    ingredient_names: list[str],
    related_dailymed_source_id: str | None = None,
) -> EvidenceRecord:
    evidence_id = f"ev_openfda_label_{artifact.document_identifier}_{section_name}"
    return EvidenceRecord(
        evidence_id=evidence_id,
        source_id=artifact.source_id,
        source_version=artifact.document_version,
        section_name=section_name,
        section_identifier=section_name,
        exact_source_passage=passage,
        content_hash=content_hash_json({"section": section_name, "passage": passage}),
        review_status="needs_review",
        source_type="openfda_drug_label",
        source_title=f"openFDA label section: {section_name}",
        canonical_url=artifact.official_source_url,
        normalized_concepts=[{"system": "rxnorm_ingredient", "display": name} for name in ingredient_names],
        related_dailymed_source_id=related_dailymed_source_id,
    )


def sync_openfda_labels(
    *,
    search: str | None = None,
    config: OpenFdaConfig | None = None,
    client: OpenFdaClient | None = None,
    max_pages: int | None = 1,
    resume: bool = True,
    related_dailymed_by_set_id: dict[str, str] | None = None,
    require_api_key: bool = False,
) -> LabelSyncResult:
    if require_api_key:
        preflight_openfda_production_sync(require_api_key=True)
    config = config or openfda_config_from_env()
    client = client or OpenFdaClient(config)
    sync_root = Path(config.sync_root)
    state = load_label_sync_state(sync_root) if resume else LabelSyncState()
    result = LabelSyncResult(state=state)
    related_map = related_dailymed_by_set_id or {}

    pages = client.paginate(
        config.label_url,
        search=search,
        limit=config.page_size,
        max_pages=max_pages,
    )
    for page in pages:
        if page.skip < state.last_skip:
            continue
        for record in page.results:
            document_id = label_document_identifier(record)
            version = str(record.get("effective_time") or record.get("version") or "unknown")
            payload = json.dumps(record, sort_keys=True).encode("utf-8")
            artifact = store_artifact(
                source_id=f"openfda:label:{document_id}",
                source_type="openfda_drug_label",
                official_source_url=config.label_url,
                publisher="FDA openFDA",
                document_identifier=document_id,
                document_version=version,
                media_type="application/json",
                payload=payload,
                license_metadata={"license": "openFDA terms of use"},
                effective_date=version if version != "unknown" else None,
            )
            result.artifacts.append(artifact)
            ingredient_names = label_ingredient_names(record)
            dailymed_ref = related_map.get(document_id)
            for section_name, passages in extract_label_sections(record).items():
                for passage in passages:
                    result.evidence_records.append(
                        _section_to_evidence(
                            section_name=section_name,
                            passage=passage,
                            artifact=artifact,
                            ingredient_names=ingredient_names,
                            related_dailymed_source_id=dailymed_ref,
                        )
                    )
            state.synced_record_count += 1
        state.last_skip = page.skip + len(page.results)
        state.updated_at = utc_now_iso()
    result.state = state
    save_label_sync_state(sync_root, state)
    return result
