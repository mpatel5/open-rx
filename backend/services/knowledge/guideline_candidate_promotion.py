"""Governed promotion gate for reviewed guideline criterion candidates (Phase 3.1c-1)."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.models.guideline_criterion_candidate import GuidelineCriterionCandidate
from backend.services.knowledge.clinical_review import criterion_content_hash
from backend.services.knowledge.combined_snapshot_builder import snapshot_content_hash
from backend.services.knowledge.guideline_candidate_promotion_validation import (
    validate_promotion_readiness,
)
from backend.services.knowledge.provenance_policy import PROVENANCE_SOURCE_EXTRACTED
from backend.services.knowledge.snapshot import (
    KnowledgeSnapshot,
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.knowledge.source_snapshot_builder import build_source_extracted_snapshot

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots"
_CANDIDATE_ROOT = _REPO_ROOT / "data" / "knowledge_candidates"


@dataclass
class GuidelinePromotionRecord:
    promotion_id: str
    snapshot_id: str
    reviewer_identity: str
    reviewed_at: str
    promoted_at: str
    candidate_ids: list[str]
    criterion_ids: list[str]
    source_quote_hashes: list[str]
    document_hashes: list[str]
    validation_results: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GuidelinePromotionResult:
    promotion_record: GuidelinePromotionRecord
    snapshot_path: Path
    approved_criteria: list[dict[str, Any]]
    evidence: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "promotion_record": self.promotion_record.to_dict(),
            "snapshot_path": str(self.snapshot_path),
            "approved_criteria_ids": [item["id"] for item in self.approved_criteria],
            "evidence_ids": [item["id"] for item in self.evidence],
        }


def _assert_snapshot_absent(snapshot_id: str, *, snapshot_root: Path) -> None:
    snapshot_path = snapshot_root / "snapshots" / snapshot_id
    if snapshot_path.exists():
        raise ValueError(f"snapshot_already_exists:{snapshot_id}")


def _build_evidence_record(candidate: GuidelineCriterionCandidate, criterion: dict[str, Any]) -> dict[str, Any]:
    provenance = candidate.source_provenance
    evidence_id = (criterion.get("evidenceIds") or [f"ev_{criterion['id'].removeprefix('crit_')}"])[0]
    return {
        "id": evidence_id,
        "sourceType": "clinical_guideline",
        "sourceTitle": provenance.get("sourceTitle") or candidate.guideline_id,
        "excerpt": candidate.source_excerpt,
        "organization": provenance.get("sourceOrganization"),
        "sectionTitle": " / ".join(provenance.get("sectionHierarchy") or []) or candidate.source_section,
        "canonicalUrl": provenance.get("canonicalUrl") or "",
        "documentVersion": candidate.guideline_version,
        "retrievedAt": provenance.get("retrievedAt"),
        "documentHash": candidate.document_hash,
        "recommendationClass": candidate.recommendation_class,
        "evidenceLevel": candidate.evidence_level,
        "sourceActionClassification": provenance.get("sourceActionClassification"),
    }


def approve_reviewed_candidate(
    candidate: GuidelineCriterionCandidate,
    *,
    snapshot_id: str,
    promotion_id: str,
    reviewer_identity: str,
    reviewed_at: str | None = None,
    validation_record_id: str | None = None,
) -> dict[str, Any]:
    """Transform a reviewed candidate into an approved, production-eligible StructuredCriterion."""
    ready, gaps = validate_promotion_readiness(candidate)
    if not ready:
        raise ValueError(f"promotion_validation_failed:{gaps}")

    reviewed_at = reviewed_at or candidate.updated_at
    promoted_at = datetime.now(UTC).isoformat()
    criterion = dict(candidate.drafted_criterion)
    criterion["knowledgeSnapshotId"] = snapshot_id
    criterion["lifecycleStatus"] = "active"
    criterion["validationMethod"] = "human_pharmacist_review"
    criterion["provenanceClassification"] = PROVENANCE_SOURCE_EXTRACTED
    criterion["sourceAuthoritative"] = True
    criterion["compatibilityBridge"] = False
    criterion["clinicalReviewStatus"] = "approved"

    provenance = dict(criterion.get("sourceProvenance") or {})
    provenance["validationRecordId"] = validation_record_id or promotion_id
    provenance["clinicalReviewer"] = reviewer_identity
    provenance["sourceQuoteHash"] = candidate.source_quote_hash
    provenance["criterionContentHash"] = criterion_content_hash(criterion)
    criterion["sourceProvenance"] = provenance

    criterion["promotionRecord"] = {
        "promotionId": promotion_id,
        "promotedFromCandidateId": candidate.candidate_id,
        "reviewerIdentity": reviewer_identity,
        "reviewedAt": reviewed_at,
        "promotedAt": promoted_at,
        "sourceQuoteHash": candidate.source_quote_hash,
        "documentHash": candidate.document_hash,
        "promotionValidation": {
            "ready": True,
            "gaps": [],
        },
    }
    provenance["promotionRecordId"] = promotion_id
    provenance["promotedFromCandidateId"] = candidate.candidate_id
    criterion["sourceProvenance"] = provenance
    return criterion


def promote_reviewed_candidates_to_snapshot(
    candidates: list[GuidelineCriterionCandidate],
    *,
    snapshot_id: str,
    description: str,
    reviewer_identity: str,
    promotion_id: str | None = None,
    snapshot_root: Path | None = None,
    candidate_root: Path | None = None,
) -> GuidelinePromotionResult:
    """
    Promote reviewed candidates into a new immutable knowledge snapshot.

    Does not activate the snapshot. Previous snapshots are retained for rollback.
    """
    if not candidates:
        raise ValueError("no_candidates_to_promote")

    root = snapshot_root or _SNAPSHOT_ROOT
    _assert_snapshot_absent(snapshot_id, snapshot_root=root)

    resolved_promotion_id = promotion_id or f"promo_{uuid.uuid4().hex[:12]}"
    approved: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    candidate_ids: list[str] = []
    validation_results: dict[str, Any] = {}

    for candidate in candidates:
        ready, gaps = validate_promotion_readiness(candidate)
        validation_results[candidate.candidate_id] = {"ready": ready, "gaps": gaps}
        if not ready:
            raise ValueError(f"promotion_validation_failed:{candidate.candidate_id}:{gaps}")
        criterion = approve_reviewed_candidate(
            candidate,
            snapshot_id=snapshot_id,
            promotion_id=resolved_promotion_id,
            reviewer_identity=reviewer_identity,
            reviewed_at=candidate.updated_at,
            validation_record_id=resolved_promotion_id,
        )
        approved.append(criterion)
        evidence.append(_build_evidence_record(candidate, criterion))
        candidate_ids.append(candidate.candidate_id)

    snapshot_path = build_source_extracted_snapshot(
        snapshot_id=snapshot_id,
        criteria=approved,
        evidence=evidence,
        description=description,
        output_root=root / "snapshots" / snapshot_id,
        allow_promoted_only=True,
        mark_active=False,
        source_label="Guideline candidate promotion gate",
    )

    snapshot_hash = snapshot_content_hash(snapshot_id, snapshot_root=root)
    manifest_path = snapshot_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["promotion_id"] = resolved_promotion_id
    manifest["promoted_from_candidate_ids"] = candidate_ids
    manifest["promoted_by"] = reviewer_identity
    manifest["promoted_at"] = datetime.now(UTC).isoformat()
    manifest["snapshot_content_hash"] = snapshot_hash
    manifest["activation_required"] = True
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    for path in (snapshot_path / "criteria").glob("*.json"):
        criterion = json.loads(path.read_text(encoding="utf-8"))
        provenance = dict(criterion.get("sourceProvenance") or {})
        provenance["snapshotContentHashAtPromotion"] = snapshot_hash
        criterion["sourceProvenance"] = provenance
        path.write_text(json.dumps(criterion, indent=2) + "\n", encoding="utf-8")

    promotion_record = GuidelinePromotionRecord(
        promotion_id=resolved_promotion_id,
        snapshot_id=snapshot_id,
        reviewer_identity=reviewer_identity,
        reviewed_at=max(candidate.updated_at for candidate in candidates),
        promoted_at=datetime.now(UTC).isoformat(),
        candidate_ids=candidate_ids,
        criterion_ids=[item["id"] for item in approved],
        source_quote_hashes=[candidate.source_quote_hash for candidate in candidates],
        document_hashes=sorted({candidate.document_hash for candidate in candidates}),
        validation_results=validation_results,
    )
    _write_promotion_record(
        promotion_record,
        guideline_id=candidates[0].guideline_id,
        candidate_root=candidate_root,
    )

    return GuidelinePromotionResult(
        promotion_record=promotion_record,
        snapshot_path=snapshot_path,
        approved_criteria=approved,
        evidence=evidence,
    )


def _write_promotion_record(
    record: GuidelinePromotionRecord,
    *,
    guideline_id: str,
    candidate_root: Path | None,
) -> Path:
    root = candidate_root or _CANDIDATE_ROOT
    promotions_dir = root / guideline_id / "promotions"
    promotions_dir.mkdir(parents=True, exist_ok=True)
    path = promotions_dir / f"{record.promotion_id}.json"
    path.write_text(json.dumps(record.to_dict(), indent=2) + "\n", encoding="utf-8")

    manifest_path = root / guideline_id / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["promoted"] = True
        manifest["latest_promotion_id"] = record.promotion_id
        manifest["latest_snapshot_id"] = record.snapshot_id
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path


def activate_promoted_guideline_snapshot(
    snapshot_id: str,
    *,
    snapshot_root: Path | None = None,
) -> KnowledgeSnapshot | None:
    """Explicit activation step — separate from promotion and extraction."""
    root = snapshot_root or _SNAPSHOT_ROOT
    manifest_path = root / "snapshots" / snapshot_id / "manifest.json"
    if not manifest_path.exists():
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["active"] = True
    manifest["activated_at"] = datetime.now(UTC).isoformat()
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return activate_knowledge_snapshot(snapshot_id)


def rollback_guideline_snapshot_activation() -> None:
    """Clear the active snapshot pointer while retaining all snapshot bundles."""
    deactivate_knowledge_snapshot()
