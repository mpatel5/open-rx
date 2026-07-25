"""Promote a reviewed guideline snapshot with technical validation records."""

from __future__ import annotations

import json
from pathlib import Path

from backend.services.knowledge.clinical_review import (
    attach_technical_validation_review,
    build_clinical_review_record,
    criterion_content_hash,
    write_clinical_review_record,
)
from backend.services.knowledge.combined_snapshot_builder import snapshot_content_hash

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots"


def _criterion_eligible_for_technical_validation(criterion: dict) -> bool:
    """Return whether a criterion should receive engineering technical-validation metadata."""
    if criterion.get("automaticGapEvaluationEligible") is not False:
        return True
    return criterion.get("automaticPairEvaluationEligible") is True


def promote_guideline_snapshot_with_technical_validation(
    *,
    snapshot_id: str,
    review_id: str,
    reviewer_identity: str,
    review_date: str,
    disposition: str = "technically_validated_for_parallel_staging",
    reviewer_comments: str,
    reviewer_type: str = "engineering_validation",
    validation_method: str = "automated_and_engineering_review",
    clinical_review_status: str = "pending",
    output_root: Path | None = None,
) -> Path:
    """Attach technical validation metadata to criteria and rewrite the snapshot bundle."""
    root = output_root or _SNAPSHOT_ROOT
    source_dir = root / "snapshots" / snapshot_id
    if not source_dir.exists():
        raise FileNotFoundError(f"Snapshot {snapshot_id!r} not found at {source_dir}.")

    criteria_dir = source_dir / "criteria"
    criteria_files = sorted(criteria_dir.glob("*.json"))
    if not criteria_files:
        raise ValueError(f"Snapshot {snapshot_id!r} has no criteria to review.")

    review_metadata = {
        "review_id": review_id,
        "review_disposition": disposition,
        "review_date": review_date,
        "reviewer_identity": reviewer_identity,
        "reviewer_type": reviewer_type,
        "validation_method": validation_method,
        "clinical_review_status": clinical_review_status,
    }
    for path in criteria_files:
        criterion = json.loads(path.read_text())
        if not _criterion_eligible_for_technical_validation(criterion):
            continue
        promoted = attach_technical_validation_review(criterion, review_record=review_metadata)
        path.write_text(json.dumps(promoted, indent=2) + "\n")

    manifest_path = source_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["clinical_review_status"] = clinical_review_status
    manifest["technical_validation_status"] = disposition
    manifest["clinical_review_record_ids"] = [review_id]
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    snapshot_hash = snapshot_content_hash(snapshot_id, snapshot_root=root)
    for path in criteria_files:
        criterion = json.loads(path.read_text())
        if not _criterion_eligible_for_technical_validation(criterion):
            continue
        provenance = dict(criterion.get("sourceProvenance") or {})
        provenance["criterionContentHash"] = criterion_content_hash(criterion)
        provenance["snapshotContentHashAtReview"] = snapshot_hash
        criterion["sourceProvenance"] = provenance
        path.write_text(json.dumps(criterion, indent=2) + "\n")

    manifest["snapshot_content_hash"] = snapshot_content_hash(snapshot_id, snapshot_root=root)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    snapshot_hash = snapshot_content_hash(snapshot_id, snapshot_root=root)
    reviews_dir = source_dir / "reviews"
    reviews_dir.mkdir(parents=True, exist_ok=True)
    for path in criteria_files:
        criterion = json.loads(path.read_text())
        if not _criterion_eligible_for_technical_validation(criterion):
            continue
        review_record = build_clinical_review_record(
            review_id=review_id,
            reviewer_identity=reviewer_identity,
            review_date=review_date,
            disposition=disposition,
            reviewer_comments=reviewer_comments,
            criterion=criterion,
            snapshot_id=snapshot_id,
            reviewer_type=reviewer_type,
            validation_method=validation_method,
            clinical_review_status=clinical_review_status,
            snapshot_root=root,
        )
        review_record["criterion_content_hash"] = criterion_content_hash(criterion)
        review_record["snapshot_content_hash"] = snapshot_hash
        write_clinical_review_record(
            snapshot_id=snapshot_id,
            review_record=review_record,
            snapshot_root=root,
        )
    return source_dir


# Backward-compatible alias for callers expecting the prior function name.
promote_guideline_snapshot_with_clinical_review = promote_guideline_snapshot_with_technical_validation
