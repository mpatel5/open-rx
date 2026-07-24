"""Load versioned governed clinical policy snapshots (severity, hierarchy, conflicts)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.models.clinical_contract import ClinicalSeverity

_REPO_ROOT = Path(__file__).resolve().parents[3]
_POLICY_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots" / "policy_snapshots"
_ACTIVE_POINTER = _REPO_ROOT / "data" / "knowledge_snapshots" / "active.json"


@dataclass(frozen=True)
class ClinicalPolicySnapshot:
    policy_snapshot_id: str
    manifest: dict[str, Any]
    hash: str

    @property
    def severity_policy_version(self) -> str:
        return str(self.manifest.get("severity_policy_version") or "unknown")

    @property
    def source_conflict_policy_version(self) -> str:
        return str(self.manifest.get("source_conflict_policy_version") or "unknown")

    @property
    def ranking_policy_version(self) -> str:
        return str(self.manifest.get("ranking_policy_version") or "unknown")


def _read_active_pointer() -> dict[str, Any]:
    if not _ACTIVE_POINTER.exists():
        return {}
    try:
        return json.loads(_ACTIVE_POINTER.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def _policy_hash(manifest: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]


def _load_policy_file(policy_snapshot_id: str) -> ClinicalPolicySnapshot | None:
    path = _POLICY_ROOT / f"{policy_snapshot_id}.json"
    if not path.exists():
        return None
    manifest = json.loads(path.read_text())
    return ClinicalPolicySnapshot(
        policy_snapshot_id=policy_snapshot_id,
        manifest=manifest,
        hash=_policy_hash(manifest),
    )


@lru_cache(maxsize=4)
def active_clinical_policy_snapshot() -> ClinicalPolicySnapshot | None:
    """
    Return the active governed clinical-policy snapshot.

    Severity mapping, source hierarchy, and conflict-resolution policy are read
    only from this artifact — not from application code or ordinary config.
    """
    pointer = _read_active_pointer()
    policy_id = pointer.get("active_policy_snapshot_id")
    if policy_id is None:
        return None
    policy_id = str(policy_id).strip()
    if not policy_id:
        return None
    return _load_policy_file(policy_id)


def clear_policy_cache() -> None:
    active_clinical_policy_snapshot.cache_clear()


def compiled_severity_patterns(policy: ClinicalPolicySnapshot) -> list[tuple[re.Pattern[str], ClinicalSeverity]]:
    mapping = policy.manifest.get("severity_mapping") or {}
    compiled: list[tuple[re.Pattern[str], ClinicalSeverity]] = []
    for entry in mapping.get("patterns") or []:
        if not isinstance(entry, dict):
            continue
        pattern = entry.get("pattern")
        severity = entry.get("severity")
        if not pattern or severity not in {"high", "medium", "low"}:
            continue
        flags = re.I if str(entry.get("flags") or "").lower() == "i" else 0
        compiled.append((re.compile(str(pattern), flags), severity))
    return compiled


def legacy_severity_map(policy: ClinicalPolicySnapshot) -> dict[str, ClinicalSeverity]:
    mapping = policy.manifest.get("severity_mapping") or {}
    raw = mapping.get("legacy_severity_map") or {}
    result: dict[str, ClinicalSeverity] = {}
    for key, value in raw.items():
        if value in {"high", "medium", "low"}:
            result[str(key).lower()] = value
    return result


def default_severity(policy: ClinicalPolicySnapshot) -> ClinicalSeverity:
    mapping = policy.manifest.get("severity_mapping") or {}
    value = mapping.get("default_severity") or "medium"
    return value if value in {"high", "medium", "low"} else "medium"


def source_hierarchy(policy: ClinicalPolicySnapshot) -> list[dict[str, Any]]:
    rows = policy.manifest.get("source_hierarchy") or []
    return sorted(
        [row for row in rows if isinstance(row, dict)],
        key=lambda row: int(row.get("rank") or 999),
    )


def source_conflict_policy(policy: ClinicalPolicySnapshot) -> dict[str, Any]:
    return dict(policy.manifest.get("source_conflict_policy") or {})
