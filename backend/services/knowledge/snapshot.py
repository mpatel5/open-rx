"""Versioned knowledge snapshot activation and policy snapshot state."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots"
_ACTIVE_POINTER = _SNAPSHOT_ROOT / "active.json"


def _load_json_directory(directory: Path) -> tuple[dict[str, Any], ...]:
    if not directory.is_dir():
        return ()
    records: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        records.append(json.loads(path.read_text()))
    return tuple(records)


@dataclass(frozen=True)
class KnowledgeSnapshot:
    snapshot_id: str
    manifest: dict[str, Any]
    criteria: tuple[dict[str, Any], ...]
    evidence: tuple[dict[str, Any], ...]
    policy_snapshot_id: str
    policy_snapshot_hash: str
    entity_groups: tuple[dict[str, Any], ...] = ()
    recommendations: tuple[dict[str, Any], ...] = ()
    screening_instruments: tuple[dict[str, Any], ...] = ()
    test_cases: tuple[dict[str, Any], ...] = ()
    safety_signals: tuple[dict[str, Any], ...] = ()
    intervention_pathways: tuple[dict[str, Any], ...] = ()
    source_artifacts: tuple[dict[str, Any], ...] = ()
    patient_education_resources: tuple[dict[str, Any], ...] = ()
    knowledge_reviews: tuple[dict[str, Any], ...] = ()

    @property
    def is_active(self) -> bool:
        return bool(self.manifest.get("active"))

    @property
    def hash(self) -> str:
        payload = {
            "snapshot_id": self.snapshot_id,
            "manifest": self.manifest,
            "criteria_ids": sorted(item.get("id") for item in self.criteria if item.get("id")),
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def require_governed_knowledge() -> bool:
    """When true, legacy curated clinical paths must not emit findings."""
    return os.environ.get("OPENRX_REQUIRE_GOVERNED_KNOWLEDGE", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def governed_clinical_mode() -> str:
    """legacy | governed | parallel"""
    if require_governed_knowledge():
        return "governed"
    if os.environ.get("OPENRX_GOVERNED_PARALLEL", "").strip().lower() in {"1", "true", "yes"}:
        return "parallel"
    return "legacy"


def _read_active_pointer() -> dict[str, Any]:
    if not _ACTIVE_POINTER.exists():
        return {}
    try:
        return json.loads(_ACTIVE_POINTER.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def _load_snapshot(snapshot_id: str) -> KnowledgeSnapshot | None:
    manifest_path = _SNAPSHOT_ROOT / "snapshots" / snapshot_id / "manifest.json"
    if not manifest_path.exists():
        return None
    manifest = json.loads(manifest_path.read_text())
    snapshot_root = manifest_path.parent
    criteria = list(_load_json_directory(snapshot_root / "criteria"))
    evidence = list(_load_json_directory(snapshot_root / "evidence"))
    entity_groups = list(_load_json_directory(snapshot_root / "entity_groups"))
    recommendations = list(_load_json_directory(snapshot_root / "recommendations"))
    screening_instruments = list(_load_json_directory(snapshot_root / "screening_instruments"))
    test_cases = list(_load_json_directory(snapshot_root / "test_cases"))
    safety_signals = list(_load_json_directory(snapshot_root / "safety_signals"))
    intervention_pathways = list(_load_json_directory(snapshot_root / "intervention_pathways"))
    source_artifacts = list(_load_json_directory(snapshot_root / "source_artifacts"))
    patient_education_resources = list(
        _load_json_directory(snapshot_root / "patient_education_resources")
    )
    knowledge_reviews = list(_load_json_directory(snapshot_root / "knowledge_reviews"))
    policy_path = _SNAPSHOT_ROOT / "policy_snapshots" / f"{manifest.get('policy_snapshot_id', 'default')}.json"
    policy_manifest: dict[str, Any] = {}
    if policy_path.exists():
        policy_manifest = json.loads(policy_path.read_text())
    policy_hash = hashlib.sha256(json.dumps(policy_manifest, sort_keys=True).encode()).hexdigest()[:16]
    return KnowledgeSnapshot(
        snapshot_id=snapshot_id,
        manifest=manifest,
        criteria=tuple(criteria),
        evidence=tuple(evidence),
        policy_snapshot_id=str(manifest.get("policy_snapshot_id") or "default"),
        policy_snapshot_hash=policy_hash,
        entity_groups=tuple(entity_groups),
        recommendations=tuple(recommendations),
        screening_instruments=tuple(screening_instruments),
        test_cases=tuple(test_cases),
        safety_signals=tuple(safety_signals),
        intervention_pathways=tuple(intervention_pathways),
        source_artifacts=tuple(source_artifacts),
        patient_education_resources=tuple(patient_education_resources),
        knowledge_reviews=tuple(knowledge_reviews),
    )


@lru_cache(maxsize=4)
def active_knowledge_snapshot() -> KnowledgeSnapshot | None:
    """
    Return the active governed knowledge snapshot, if any.

    Invariant 8: with no active snapshot, governed evaluation produces zero findings.

    Staging override: set ``OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT`` to a snapshot id to
    activate governed knowledge without editing ``active.json``.
    """
    env_snapshot_id = os.environ.get("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", "").strip()
    if env_snapshot_id:
        snapshot = _load_snapshot(env_snapshot_id)
        if snapshot is None:
            return None
        # Staging override may activate inactive production-candidate snapshots.
        return snapshot

    pointer = _read_active_pointer()
    snapshot_id = pointer.get("active_snapshot_id")
    if not snapshot_id:
        return None
    snapshot = _load_snapshot(str(snapshot_id))
    if snapshot is None or not snapshot.is_active:
        return None
    return snapshot


from backend.services.knowledge.policy_loader import clear_policy_cache


def deactivate_knowledge_snapshot() -> None:
    """Test/admin helper — clears active knowledge snapshot pointer."""
    pointer = _read_active_pointer()
    pointer["active_snapshot_id"] = None
    _ACTIVE_POINTER.parent.mkdir(parents=True, exist_ok=True)
    _ACTIVE_POINTER.write_text(json.dumps(pointer, indent=2))
    active_knowledge_snapshot.cache_clear()


def deactivate_clinical_policy_snapshot() -> None:
    """Test/admin helper — clears active clinical-policy snapshot pointer."""
    pointer = _read_active_pointer()
    pointer["active_policy_snapshot_id"] = None
    _ACTIVE_POINTER.parent.mkdir(parents=True, exist_ok=True)
    _ACTIVE_POINTER.write_text(json.dumps(pointer, indent=2))
    clear_policy_cache()


def activate_knowledge_snapshot(snapshot_id: str) -> KnowledgeSnapshot | None:
    """Test/admin helper — points active.json at a snapshot directory."""
    snapshot = _load_snapshot(snapshot_id)
    if snapshot is None:
        return None
    pointer = _read_active_pointer()
    pointer["active_snapshot_id"] = snapshot_id
    _ACTIVE_POINTER.parent.mkdir(parents=True, exist_ok=True)
    _ACTIVE_POINTER.write_text(json.dumps(pointer, indent=2))
    active_knowledge_snapshot.cache_clear()
    return snapshot
