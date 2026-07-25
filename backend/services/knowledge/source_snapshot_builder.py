"""Build production-eligible knowledge snapshots from source_extracted criteria only."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from backend.services.knowledge.provenance_policy import (
    PROVENANCE_SOURCE_EXTRACTED,
    has_complete_source_provenance,
    is_production_eligible_criterion,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots"


def _snapshot_criterion_eligible(raw: dict[str, Any], *, require_active_lifecycle: bool) -> bool:
    if require_active_lifecycle:
        return is_production_eligible_criterion(raw)
    return (
        raw.get("provenanceClassification") == PROVENANCE_SOURCE_EXTRACTED
        and not raw.get("compatibilityBridge")
        and has_complete_source_provenance(raw)
    )


def build_source_extracted_snapshot(
    *,
    snapshot_id: str,
    criteria: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    description: str,
    output_root: Path | None = None,
    allow_promoted_only: bool = True,
    mark_active: bool = False,
    source_label: str = "DailyMed SPL ingestion pipeline",
) -> Path:
    """
    Write a snapshot containing only production-eligible source_extracted criteria.

    Does not read data/reference/*.json or merge proof slices by build priority.
    """
    output_root = output_root or _SNAPSHOT_ROOT / "snapshots" / snapshot_id
    if output_root.exists():
        shutil.rmtree(output_root)
    criteria_dir = output_root / "criteria"
    evidence_dir = output_root / "evidence"
    criteria_dir.mkdir(parents=True)
    evidence_dir.mkdir(parents=True)

    eligible = []
    for raw in criteria:
        if allow_promoted_only and raw.get("lifecycleStatus") != "active":
            continue
        if not _snapshot_criterion_eligible(raw, require_active_lifecycle=allow_promoted_only):
            raise ValueError(
                f"Criterion {raw.get('id')} is not eligible for source snapshot."
            )
        eligible.append(raw)

    if criteria and not eligible:
        raise ValueError("No production-eligible criteria available for source snapshot.")

    evidence_ids: set[str] = set()
    for item in eligible:
        for evidence_id in item.get("evidenceIds") or []:
            evidence_ids.add(evidence_id)

    written_criteria = 0
    for criterion in eligible:
        (criteria_dir / f"{criterion['id']}.json").write_text(
            json.dumps(criterion, indent=2) + "\n"
        )
        written_criteria += 1

    written_evidence = 0
    for record in evidence:
        if record["id"] not in evidence_ids:
            continue
        (evidence_dir / f"{record['id']}.json").write_text(
            json.dumps(record, indent=2) + "\n"
        )
        written_evidence += 1

    manifest = {
        "snapshot_id": snapshot_id,
        "snapshot_kind": "source_extracted_production",
        "production_eligible": True,
        "active": mark_active,
        "policy_snapshot_id": "clinical_policy_v1",
        "description": description,
        "validation_status": "source_span_validated",
        "source": source_label,
        "criterion_count": written_criteria,
        "evidence_count": written_evidence,
    }
    (output_root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return output_root
