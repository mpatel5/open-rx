"""Clinical review records for source-extracted knowledge criteria."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.services.knowledge.combined_snapshot_builder import snapshot_content_hash

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots"


def criterion_content_hash(criterion: dict[str, Any]) -> str:
    canonical = json.loads(json.dumps(criterion))
    provenance = canonical.get("sourceProvenance")
    if isinstance(provenance, dict):
        provenance.pop("criterionContentHash", None)
        provenance.pop("snapshotContentHashAtReview", None)
    return hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def build_clinical_review_record(
    *,
    review_id: str,
    reviewer_identity: str,
    review_date: str,
    disposition: str,
    reviewer_comments: str,
    criterion: dict[str, Any],
    snapshot_id: str,
    snapshot_root: Path | None = None,
) -> dict[str, Any]:
    provenance = criterion.get("sourceProvenance") or {}
    return {
        "review_id": review_id,
        "reviewer_identity": reviewer_identity,
        "review_date": review_date,
        "review_disposition": disposition,
        "reviewer_comments": reviewer_comments,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "criterion_id": criterion.get("id"),
        "criterion_content_hash": criterion_content_hash(criterion),
        "snapshot_id": snapshot_id,
        "snapshot_content_hash": snapshot_content_hash(snapshot_id, snapshot_root=snapshot_root or _SNAPSHOT_ROOT),
        "source_document": {
            "organization": provenance.get("sourceOrganization"),
            "title": provenance.get("sourceTitle"),
            "version": provenance.get("sourceVersion"),
            "publication_date": provenance.get("publicationDate"),
            "document_hash": provenance.get("documentHash"),
            "document_id": provenance.get("labelSetId"),
        },
        "source_section": provenance.get("sourceSection"),
        "source_section_hierarchy": provenance.get("sectionHierarchy") or [],
        "exact_source_span": provenance.get("sourceSpanOriginal") or provenance.get("sourceSpan"),
        "extracted_applicability_expression": criterion.get("applicability"),
        "source_derived_recommendation": criterion.get("sourceDerivedRecommendation"),
        "medication_concepts": (
            (criterion.get("evaluatorDerivation") or {})
            .get("gapCondition", {})
            .get("absentQualifyingMedicationConcepts")
            or []
        ),
        "evaluator_derivation": criterion.get("evaluatorDerivation"),
        "recommendation_class": provenance.get("recommendationClass"),
        "evidence_level": provenance.get("evidenceLevel"),
    }


def attach_clinical_review_to_criterion(
    criterion: dict[str, Any],
    *,
    review_record: dict[str, Any],
) -> dict[str, Any]:
    updated = dict(criterion)
    provenance = dict(updated.get("sourceProvenance") or {})
    provenance["clinicalReviewRecordId"] = review_record["review_id"]
    provenance["clinicalReviewDisposition"] = review_record["review_disposition"]
    provenance["clinicalReviewDate"] = review_record["review_date"]
    provenance["clinicalReviewer"] = review_record["reviewer_identity"]
    updated["sourceProvenance"] = provenance
    updated["lifecycleStatus"] = "active"
    updated["validationMethod"] = "human_pharmacist_review"
    updated["clinicalReviewRecordId"] = review_record["review_id"]
    return updated


def write_clinical_review_record(
    *,
    snapshot_id: str,
    review_record: dict[str, Any],
    snapshot_root: Path | None = None,
) -> Path:
    root = snapshot_root or _SNAPSHOT_ROOT
    reviews_dir = root / "snapshots" / snapshot_id / "reviews"
    reviews_dir.mkdir(parents=True, exist_ok=True)
    path = reviews_dir / f"{review_record['review_id']}.json"
    path.write_text(json.dumps(review_record, indent=2) + "\n")
    return path
