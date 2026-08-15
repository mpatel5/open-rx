"""Production operations — defaults, snapshot bootstrap, and health monitoring (Phase 3.6)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.services.knowledge.combined_snapshot_builder import merge_dailymed_source_snapshots
from backend.services.knowledge.guideline_candidate_promotion import activate_promoted_guideline_snapshot
from backend.services.knowledge.guideline_gaps_governed_runtime import (
    GOVERNED_AF_ENV,
    GOVERNED_AF_PARITY_ENV,
    GOVERNED_HYPERKALEMIA_SHADOW_ENV,
    GOVERNED_RUNTIME_MASTER_ENV,
    catalog_skip_rule_ids_for_runtime,
    governed_runtime_available_for_rule,
    governed_runtime_enabled_for_rule,
)
from backend.services.knowledge.guideline_migration_registry import (
    load_migration_coverage_registry,
    migration_rules,
    validate_migration_coverage_registry,
)
from backend.services.knowledge.snapshot import (
    _SNAPSHOT_ROOT,
    _read_active_pointer,
    active_knowledge_snapshot,
)

PRODUCTION_GUIDELINE_COMBINED_SNAPSHOT_ID = "snap_2026_08_guideline_combined_v1"
# Runtime default after TAPS cutover. Guideline-only combined remains the rebuild base.
PRODUCTION_ACTIVE_SNAPSHOT_ID = "snap_2026_08_guideline_taps_combined_v1"

PRODUCTION_GUIDELINE_INPUT_SNAPSHOTS: tuple[str, ...] = (
    "snap_2026_08_guideline_af_v1",
    "snap_2026_08_guideline_af_bleeding_v1",
    "snap_2026_08_guideline_hyperkalemia_v1",
    "snap_2026_08_guideline_heart_failure_v1",
    "snap_2026_08_guideline_ckd_diabetes_v1",
    "snap_2026_08_guideline_diabetes_v1",
    "snap_2026_08_guideline_copd_v1",
    "snap_2026_08_guideline_asthma_v1",
    "snap_2026_08_guideline_hypertension_v1",
    "snap_2026_08_guideline_lipids_v1",
    "snap_2026_08_deprescribing_beers_v1",
)

PRODUCTION_FEATURE_FLAG_DEFAULTS: dict[str, str] = {
    GOVERNED_RUNTIME_MASTER_ENV: "1",
    GOVERNED_AF_ENV: "1",
    GOVERNED_HYPERKALEMIA_SHADOW_ENV: "1",
    "OPENRX_REQUIRE_GOVERNED_KNOWLEDGE": "1",
    "OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY": "1",
}

_DISABLE_DEFAULTS_ENV = "OPENRX_DISABLE_PRODUCTION_DEFAULTS"


def production_defaults_disabled() -> bool:
    return os.environ.get(_DISABLE_DEFAULTS_ENV, "").strip().lower() in {"1", "true", "yes"}


def apply_production_defaults() -> dict[str, str]:
    """
    Apply production feature-flag defaults when not explicitly set.

    Set ``OPENRX_DISABLE_PRODUCTION_DEFAULTS=1`` to opt out (tests, local legacy debugging).
    """
    applied: dict[str, str] = {}
    if production_defaults_disabled():
        return applied
    for name, value in PRODUCTION_FEATURE_FLAG_DEFAULTS.items():
        if os.environ.get(name, "").strip():
            continue
        os.environ[name] = value
        applied[name] = value
    return applied


def governed_guideline_catalog_runtime_disabled() -> bool:
    """When true, the frozen guideline optimizer catalog must not run in production."""
    return os.environ.get(GOVERNED_RUNTIME_MASTER_ENV, "").strip().lower() in {"1", "true", "yes"}


def build_production_guideline_snapshot(
    *,
    output_snapshot_id: str = PRODUCTION_GUIDELINE_COMBINED_SNAPSHOT_ID,
    snapshot_root: Path | None = None,
    mark_active: bool = False,
) -> Path:
    """Merge domain source-extracted guideline snapshots into one production bundle."""
    path, _report = merge_dailymed_source_snapshots(
        output_snapshot_id=output_snapshot_id,
        input_snapshot_ids=list(PRODUCTION_GUIDELINE_INPUT_SNAPSHOTS),
        description="Combined governed guideline gaps — production default (Phase 3.6)",
        snapshot_root=snapshot_root,
        mark_active=mark_active,
    )
    return path


def _snapshot_manifest_exists(root: Path, snapshot_id: str) -> bool:
    return (root / "snapshots" / snapshot_id / "manifest.json").exists()


def resolve_production_active_snapshot_id(*, snapshot_root: Path | None = None) -> str:
    """Prefer the TAPS-cutover bundle when present; otherwise guideline-only combined."""
    root = snapshot_root or _SNAPSHOT_ROOT
    if _snapshot_manifest_exists(root, PRODUCTION_ACTIVE_SNAPSHOT_ID):
        return PRODUCTION_ACTIVE_SNAPSHOT_ID
    return PRODUCTION_GUIDELINE_COMBINED_SNAPSHOT_ID


def ensure_production_guideline_snapshot(
    *,
    snapshot_root: Path | None = None,
    activate: bool = True,
    force_rebuild: bool = False,
) -> dict[str, Any]:
    """Build the combined guideline snapshot if missing and optionally activate production default."""
    root = snapshot_root or _SNAPSHOT_ROOT
    output_path = root / "snapshots" / PRODUCTION_GUIDELINE_COMBINED_SNAPSHOT_ID
    built = False
    if force_rebuild and output_path.exists():
        import shutil

        shutil.rmtree(output_path)
    if not (output_path / "manifest.json").exists():
        build_production_guideline_snapshot(snapshot_root=root)
        built = True
    active_snapshot_id = resolve_production_active_snapshot_id(snapshot_root=root)
    activated = False
    if activate:
        snapshot = activate_promoted_guideline_snapshot(
            active_snapshot_id,
            snapshot_root=root,
        )
        activated = snapshot is not None
        from backend.services.knowledge.snapshot import active_knowledge_snapshot as _aks

        _aks.cache_clear()
    manifest = {}
    manifest_path = root / "snapshots" / active_snapshot_id / "manifest.json"
    if manifest_path.exists():
        import json

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "snapshot_id": active_snapshot_id,
        "guideline_combined_snapshot_id": PRODUCTION_GUIDELINE_COMBINED_SNAPSHOT_ID,
        "built": built,
        "activated": activated,
        "criterion_count": manifest.get("criterion_count"),
        "path": str(root / "snapshots" / active_snapshot_id),
    }


def _rule_governed_readiness(
    rule: dict[str, Any],
    *,
    snapshot,
) -> dict[str, Any]:
    rule_id = str(rule.get("rule_id") or "")
    enabled = governed_runtime_enabled_for_rule(rule)
    available = governed_runtime_available_for_rule(rule, snapshot)
    return {
        "rule_id": rule_id,
        "migration_status": rule.get("migration_status"),
        "governed_criterion_id": rule.get("governed_criterion_id"),
        "runtime_enabled": enabled,
        "criterion_available": available,
        "catalog_suppressed": enabled and str(rule.get("migration_status")) == "catalog_retired",
        "ready": enabled and available,
    }


def build_production_health_report() -> dict[str, Any]:
    """Operational health — registry, active snapshot, governed rule readiness."""
    registry_ok, registry_gaps = validate_migration_coverage_registry()
    registry = load_migration_coverage_registry()
    snapshot = active_knowledge_snapshot()
    pointer = _read_active_pointer()
    rules = migration_rules(registry)
    readiness = [_rule_governed_readiness(rule, snapshot=snapshot) for rule in rules]
    missing_criteria = [
        item["rule_id"]
        for item in readiness
        if item["runtime_enabled"] and not item["criterion_available"]
    ]
    catalog_suppressed = catalog_skip_rule_ids_for_runtime(registry=registry, snapshot=snapshot)
    parity_issues = [
        item["rule_id"]
        for item in rules
        if str(item.get("migration_status")) == "catalog_retired"
        and (item.get("parity") or {}).get("passed") is not True
    ]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "registry_valid": registry_ok,
        "registry_gaps": registry_gaps,
        "active_snapshot_id": pointer.get("active_snapshot_id"),
        "loaded_snapshot_id": snapshot.snapshot_id if snapshot else None,
        "loaded_criterion_count": len(snapshot.criteria) if snapshot else 0,
        "production_defaults_disabled": production_defaults_disabled(),
        "governed_catalog_suppressed": governed_guideline_catalog_runtime_disabled(),
        "catalog_skip_rule_ids": sorted(catalog_suppressed),
        "governed_rule_readiness": readiness,
        "missing_governed_criteria": missing_criteria,
        "parity_issues": parity_issues,
        "healthy": registry_ok
        and snapshot is not None
        and not missing_criteria
        and not parity_issues,
    }


def bootstrap_production_operations(*, activate_snapshot: bool = True) -> dict[str, Any]:
    """Apply production defaults and ensure the combined guideline snapshot is active."""
    defaults = apply_production_defaults()
    snapshot_status = ensure_production_guideline_snapshot(activate=activate_snapshot)
    health = build_production_health_report()
    return {
        "defaults_applied": defaults,
        "snapshot": snapshot_status,
        "health": health,
    }
