"""Knowledge Management dashboard — operational read/write API for the governed lifecycle."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.services.knowledge.guideline_candidate_pipeline import (
    candidate_summary,
    load_guideline_criterion_candidate,
)
from backend.services.knowledge.guideline_candidate_promotion import (
    activate_promoted_guideline_snapshot,
    promote_reviewed_candidates_to_snapshot,
    rollback_guideline_snapshot_activation,
)
from backend.services.knowledge.guideline_candidate_validation import (
    mark_candidate_rejected,
    mark_candidate_reviewed,
)
from backend.services.knowledge.guideline_migration_registry import (
    load_migration_coverage_registry,
    migration_rules,
    validate_migration_coverage_registry,
)
from backend.services.knowledge.guideline_gaps_governed_runtime import (
    GOVERNED_AF_ENV,
    GOVERNED_AF_PARITY_ENV,
    GOVERNED_HYPERKALEMIA_SHADOW_ENV,
    GOVERNED_RUNTIME_MASTER_ENV,
)
from backend.services.knowledge.snapshot import (
    _SNAPSHOT_ROOT,
    _read_active_pointer,
    active_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_CANDIDATE_ROOT = _REPO_ROOT / "data" / "knowledge_candidates"


def _snapshot_manifest(snapshot_id: str) -> dict[str, Any] | None:
    manifest_path = _SNAPSHOT_ROOT / "snapshots" / snapshot_id / "manifest.json"
    if not manifest_path.exists():
        return None
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def list_snapshot_history() -> list[dict[str, Any]]:
    snapshots_dir = _SNAPSHOT_ROOT / "snapshots"
    if not snapshots_dir.is_dir():
        return []
    pointer = _read_active_pointer()
    active_id = pointer.get("active_snapshot_id")
    rows: list[dict[str, Any]] = []
    for path in sorted(snapshots_dir.iterdir()):
        if not path.is_dir():
            continue
        manifest = _snapshot_manifest(path.name) or {}
        rows.append({
            "snapshot_id": path.name,
            "active": path.name == active_id,
            "manifest_active": bool(manifest.get("active")),
            "description": manifest.get("description"),
            "snapshot_kind": manifest.get("snapshot_kind"),
            "criterion_count": manifest.get("criterion_count"),
            "promotion_id": manifest.get("promotion_id"),
            "promoted_at": manifest.get("promoted_at"),
            "activated_at": manifest.get("activated_at"),
            "activation_required": manifest.get("activation_required"),
        })
    rows.sort(key=lambda item: item["snapshot_id"], reverse=True)
    return rows


def get_active_snapshot_status() -> dict[str, Any]:
    pointer = _read_active_pointer()
    snapshot = active_knowledge_snapshot()
    return {
        "active_snapshot_id": pointer.get("active_snapshot_id"),
        "active_policy_snapshot_id": pointer.get("active_policy_snapshot_id"),
        "loaded_snapshot_id": snapshot.snapshot_id if snapshot else None,
        "criterion_count": len(snapshot.criteria) if snapshot else 0,
        "policy_snapshot_id": snapshot.policy_snapshot_id if snapshot else None,
        "env_override": os.environ.get("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT") or None,
    }


def list_candidate_packages() -> list[dict[str, Any]]:
    if not _CANDIDATE_ROOT.is_dir():
        return []
    packages: list[dict[str, Any]] = []
    for path in sorted(_CANDIDATE_ROOT.iterdir()):
        if not path.is_dir():
            continue
        manifest_path = path / "manifest.json"
        if not manifest_path.exists():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        candidates_dir = path / "candidates"
        candidate_files = sorted(candidates_dir.glob("*.json")) if candidates_dir.is_dir() else []
        packages.append({
            "guideline_id": manifest.get("guideline_id") or path.name,
            "candidate_count": manifest.get("candidate_count", len(candidate_files)),
            "promoted": bool(manifest.get("promoted")),
            "latest_promotion_id": manifest.get("latest_promotion_id"),
            "latest_snapshot_id": manifest.get("latest_snapshot_id"),
            "candidates": [item.stem for item in candidate_files],
        })
    return packages


def list_candidates_for_guideline(guideline_id: str) -> list[dict[str, Any]]:
    candidates_dir = _CANDIDATE_ROOT / guideline_id / "candidates"
    if not candidates_dir.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(candidates_dir.glob("*.json")):
        candidate = load_guideline_criterion_candidate(path)
        rows.append({
            **candidate_summary(candidate),
            "route_id": candidate.route_id,
            "recommended_action": candidate.recommended_action,
            "source_excerpt": candidate.source_excerpt,
            "updated_at": candidate.updated_at,
        })
    return rows


def get_candidate_detail(guideline_id: str, candidate_id: str) -> dict[str, Any]:
    path = _CANDIDATE_ROOT / guideline_id / "candidates" / f"{candidate_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"candidate_not_found:{guideline_id}/{candidate_id}")
    candidate = load_guideline_criterion_candidate(path)
    return candidate.to_dict()


def review_candidate(
    guideline_id: str,
    candidate_id: str,
    *,
    disposition: str,
    reviewer_identity: str,
) -> dict[str, Any]:
    path = _CANDIDATE_ROOT / guideline_id / "candidates" / f"{candidate_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"candidate_not_found:{guideline_id}/{candidate_id}")
    candidate = load_guideline_criterion_candidate(path)
    if disposition == "reviewed":
        updated = mark_candidate_reviewed(candidate)
    elif disposition == "rejected":
        updated = mark_candidate_rejected(candidate)
    else:
        raise ValueError(f"invalid_review_disposition:{disposition}")
    payload = updated.to_dict()
    payload["reviewed_by"] = reviewer_identity
    payload["reviewed_at"] = datetime.now(UTC).isoformat()
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def promote_candidates(
    guideline_id: str,
    candidate_ids: list[str],
    *,
    snapshot_id: str,
    description: str,
    reviewer_identity: str,
) -> dict[str, Any]:
    candidates = []
    for candidate_id in candidate_ids:
        path = _CANDIDATE_ROOT / guideline_id / "candidates" / f"{candidate_id}.json"
        if not path.exists():
            raise FileNotFoundError(f"candidate_not_found:{candidate_id}")
        candidates.append(load_guideline_criterion_candidate(path))
    result = promote_reviewed_candidates_to_snapshot(
        candidates,
        snapshot_id=snapshot_id,
        description=description,
        reviewer_identity=reviewer_identity,
    )
    return result.to_dict()


def activate_snapshot(snapshot_id: str) -> dict[str, Any]:
    snapshot = activate_promoted_guideline_snapshot(snapshot_id)
    if snapshot is None:
        raise FileNotFoundError(f"snapshot_not_found:{snapshot_id}")
    return {
        "snapshot_id": snapshot.snapshot_id,
        "active": True,
        "criterion_count": len(snapshot.criteria),
    }


def rollback_activation() -> dict[str, Any]:
    rollback_guideline_snapshot_activation()
    deactivate_knowledge_snapshot()
    return {"active_snapshot_id": None, "rolled_back": True}


def get_runtime_feature_flags() -> list[dict[str, Any]]:
    flags = [
        ("OPENRX_REQUIRE_GOVERNED_KNOWLEDGE", "Require governed knowledge (disable legacy clinical)"),
        ("OPENRX_GOVERNED_PARALLEL", "Run governed and legacy paths in parallel"),
        (GOVERNED_AF_ENV, "AF governed runtime authority"),
        (GOVERNED_AF_PARITY_ENV, "AF parity audit mode"),
        (GOVERNED_HYPERKALEMIA_SHADOW_ENV, "Hyperkalemia governed shadow runtime"),
        (GOVERNED_RUNTIME_MASTER_ENV, "Master governed runtime for retired catalog rules"),
        ("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", "Staging snapshot override"),
    ]
    return [
        {
            "name": name,
            "description": description,
            "enabled": bool(os.environ.get(name, "").strip().lower() in {"1", "true", "yes"})
            or bool(os.environ.get(name, "").strip()),
            "value": os.environ.get(name) or None,
        }
        for name, description in flags
    ]


def get_migration_registry_summary() -> dict[str, Any]:
    registry = load_migration_coverage_registry()
    validate_migration_coverage_registry()
    rules = migration_rules(registry)
    by_status: dict[str, int] = {}
    by_domain: dict[str, int] = {}
    for rule in rules:
        status = str(rule.get("migration_status") or "unknown")
        domain = str(rule.get("clinical_domain") or "unknown")
        by_status[status] = by_status.get(status, 0) + 1
        by_domain[domain] = by_domain.get(domain, 0) + 1
    return {
        "registry_version": registry.get("registry_version"),
        "last_updated": registry.get("last_updated"),
        "rule_count": len(rules),
        "by_status": by_status,
        "by_domain": by_domain,
        "recommended_domain_order": registry.get("recommended_domain_order") or [],
        "rules": rules,
    }


def list_promotion_history(guideline_id: str | None = None) -> list[dict[str, Any]]:
    root = _CANDIDATE_ROOT
    if guideline_id:
        roots = [root / guideline_id]
    else:
        roots = [path for path in root.iterdir() if path.is_dir()] if root.is_dir() else []
    records: list[dict[str, Any]] = []
    for package_root in roots:
        promotions_dir = package_root / "promotions"
        if not promotions_dir.is_dir():
            continue
        for path in sorted(promotions_dir.glob("*.json")):
            records.append(json.loads(path.read_text(encoding="utf-8")))
    records.sort(key=lambda item: item.get("promoted_at") or "", reverse=True)
    return records


def get_provenance_for_criterion(criterion_id: str) -> dict[str, Any]:
    for snapshot in list_snapshot_history():
        criteria_path = _SNAPSHOT_ROOT / "snapshots" / snapshot["snapshot_id"] / "criteria" / f"{criterion_id}.json"
        if not criteria_path.exists():
            continue
        criterion = json.loads(criteria_path.read_text(encoding="utf-8"))
        evidence_rows = []
        evidence_dir = criteria_path.parent.parent / "evidence"
        for evidence_id in criterion.get("evidenceIds") or []:
            evidence_path = evidence_dir / f"{evidence_id}.json"
            if evidence_path.exists():
                evidence_rows.append(json.loads(evidence_path.read_text(encoding="utf-8")))
        return {
            "snapshot_id": snapshot["snapshot_id"],
            "criterion": criterion,
            "evidence": evidence_rows,
            "source_provenance": criterion.get("sourceProvenance") or {},
            "promotion_record": criterion.get("promotionRecord"),
        }
    raise FileNotFoundError(f"criterion_not_found:{criterion_id}")


def build_knowledge_dashboard() -> dict[str, Any]:
    from backend.services.knowledge.production_ops import build_production_health_report

    substance_ops_snapshots = [
        "snap_2026_08_substance_evidence_v2",
        "snap_2026_08_substance_evidence_v1",
    ]
    return {
        "active_snapshot": get_active_snapshot_status(),
        "snapshots": list_snapshot_history()[:20],
        "candidate_packages": list_candidate_packages(),
        "migration_registry": get_migration_registry_summary(),
        "feature_flags": get_runtime_feature_flags(),
        "promotion_history": list_promotion_history()[:20],
        "production_health": build_production_health_report(),
        "knowledge_ops": {
            "substance_review_snapshots": substance_ops_snapshots,
            "workflow": [
                "evidence",
                "candidate",
                "knowledge_review",
                "approved",
                "snapshot",
                "parallel",
                "production",
            ],
        },
        "generated_at": datetime.now(UTC).isoformat(),
    }


def build_substance_knowledge_ops_dashboard(snapshot_id: str, criterion_id: str | None = None) -> dict[str, Any]:
    from backend.services.knowledge.knowledge_review import build_candidate_knowledge_ops_panel

    panel = build_candidate_knowledge_ops_panel(snapshot_id, criterion_id=criterion_id)
    panel["generated_at"] = datetime.now(UTC).isoformat()
    return panel
