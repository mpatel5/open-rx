"""Build immutable AnalysisVersion records for each analysis run."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.models.clinical_contract import AnalysisVersion
from backend.services.findings.source_conflict_policy import source_conflict_policy_version
from backend.services.findings.source_strength_policy import severity_policy_version
from backend.services.knowledge.policy_loader import active_clinical_policy_snapshot


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _engine_commit_hash() -> str:
    env_hash = os.environ.get("OPENRX_ENGINE_COMMIT_HASH") or os.environ.get("GIT_COMMIT")
    if env_hash:
        return env_hash.strip()
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def _engine_build_id() -> str:
    return (
        os.environ.get("OPENRX_ENGINE_BUILD_ID")
        or os.environ.get("BUILD_ID")
        or "dev"
    ).strip()


def _reference_manifest_version() -> str:
    try:
        from backend.reference_db import clinical_catalog_stats

        stats = clinical_catalog_stats()
        return str(stats.get("catalog_count") or "0")
    except Exception:
        return "0"


def _knowledge_snapshot_parts(result: dict) -> tuple[str, str, list[str], str, str | None]:
    """Derive snapshot identifiers from reference DB + pipeline metadata."""
    manifest_token = _reference_manifest_version()
    knowledge_snapshot_id = f"snap_ref_manifest_{manifest_token}"

    catalog_versions: dict[str, Any] = {}
    try:
        from backend.reference_db import reference_db_stats

        stats = reference_db_stats()
        for row in stats.get("catalogs") or []:
            if isinstance(row, dict) and row.get("catalog_id"):
                catalog_versions[str(row["catalog_id"])] = row.get("catalog_version")
    except Exception:
        pass

    # Pipeline may carry guideline index versions in future; collect what exists today.
    guideline_ids: list[str] = []
    guideline_report = result.get("guideline_report") or {}
    for finding in guideline_report.get("findings") or []:
        doc_id = finding.get("document_id") or finding.get("guideline")
        if doc_id:
            guideline_ids.append(str(doc_id))
    guideline_ids = sorted(set(guideline_ids))

    hash_payload = {
        "manifest": manifest_token,
        "catalog_versions": catalog_versions,
        "guideline_ids": guideline_ids,
    }
    knowledge_snapshot_hash = hashlib.sha256(
        json.dumps(hash_payload, sort_keys=True).encode()
    ).hexdigest()[:16]

    daily_med_snapshot_id = f"dailymed_runtime_{manifest_token}"
    medline_snapshot = result.get("medlineplus_snapshot_id")
    return knowledge_snapshot_id, knowledge_snapshot_hash, guideline_ids, daily_med_snapshot_id, medline_snapshot


def build_analysis_version(
    result: dict,
    *,
    analysis_id: str | None = None,
    generated_at: str | None = None,
) -> AnalysisVersion:
    """Attach reproducibility metadata to one analysis run."""
    knowledge_snapshot_id, knowledge_snapshot_hash, guideline_ids, daily_med_id, medline_id = (
        _knowledge_snapshot_parts(result)
    )
    policy = active_clinical_policy_snapshot()
    severity_version = severity_policy_version() or "inactive"
    ranking_version = policy.ranking_policy_version if policy else "inactive"
    conflict_version = source_conflict_policy_version() or "inactive"
    return AnalysisVersion(
        analysisId=analysis_id or str(uuid.uuid4()),
        engineBuildId=_engine_build_id(),
        engineCommitHash=_engine_commit_hash(),
        knowledgeSnapshotId=knowledge_snapshot_id,
        knowledgeSnapshotHash=knowledge_snapshot_hash,
        rankingPolicyVersion=ranking_version,
        severityPolicyVersion=severity_version,
        guidelineSnapshotIds=guideline_ids,
        dailyMedSnapshotId=daily_med_id,
        medlinePlusSnapshotId=medline_id,
        generatedAt=generated_at or _utc_now_iso(),
    )
