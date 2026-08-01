"""Governed KnowledgeReview workflow — audit trail between candidate and snapshot approval."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from backend.services.knowledge.snapshot import KnowledgeSnapshot, _load_snapshot
from backend.services.knowledge.sources.openfda.production_sync import verify_production_artifact
from backend.services.knowledge.sources.validation import validate_evidence_record
from backend.services.knowledge.substance_related_risk.registry import SUBSTANCE_RISK_FAMILY

ReviewStatus = Literal["pending", "in_review", "approved", "rejected"]
WorkflowStage = Literal[
    "candidate",
    "knowledge_review",
    "approved",
    "snapshot",
    "parallel",
    "production",
]
ChecklistStatus = Literal["complete", "pending", "waiting", "failed", "not_applicable"]


@dataclass
class KnowledgeReview:
    review_id: str
    criterion_id: str
    snapshot_id: str
    review_status: ReviewStatus = "pending"
    clinical_reviewer: str | None = None
    clinical_accuracy: bool | None = None
    evidence_complete: bool = False
    terminology_verified: bool = False
    source_provenance_verified: bool = False
    tests_passing: bool | None = None
    test_summary: dict[str, Any] = field(default_factory=dict)
    parallel_validation_status: str = "waiting"
    approved_for_snapshot: bool = False
    workflow_stage: WorkflowStage = "knowledge_review"
    checklist: dict[str, Any] = field(default_factory=dict)
    knowledge_review_packet_ref: str | None = None
    patient_language_review_ref: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_knowledge_review(record: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    review_id = str(record.get("review_id") or "")
    if not review_id:
        errors.append("knowledge_review_missing_review_id")
    if not str(record.get("criterion_id") or "") and not str(record.get("instrument_id") or ""):
        errors.append(f"knowledge_review_missing_subject_id:{review_id}")
    if not str(record.get("snapshot_id") or ""):
        errors.append(f"knowledge_review_missing_snapshot_id:{review_id}")
    if record.get("approved_for_snapshot") and str(record.get("review_status") or "") != "approved":
        errors.append(f"knowledge_review_approved_without_review_status:{review_id}")
    return errors


def _checklist_item(
    *,
    status: ChecklistStatus,
    label: str,
    detail: str | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "label": label,
        "detail": detail,
        "complete": status == "complete",
    }


def _criterion_for_review(snapshot: KnowledgeSnapshot, criterion_id: str) -> dict[str, Any] | None:
    for record in snapshot.criteria:
        if str(record.get("criterion_id") or record.get("id") or "") == criterion_id:
            return record
    return None


def _evidence_ids_for_criterion(criterion: dict[str, Any]) -> list[str]:
    refs = list(criterion.get("evidence_refs") or criterion.get("evidenceIds") or [])
    for outcome in criterion.get("outcomes") or []:
        refs.extend(outcome.get("evidence_refs") or [])
    return sorted({str(item) for item in refs if item})


def _build_review_checklist(snapshot: KnowledgeSnapshot, criterion: dict[str, Any]) -> dict[str, Any]:
    evidence_ids = _evidence_ids_for_criterion(criterion)
    evidence_records = [
        record
        for record in snapshot.evidence
        if str(record.get("id") or record.get("evidence_id") or "") in evidence_ids
    ]
    evidence_complete = bool(evidence_records) and all(
        not validate_evidence_record(record) for record in evidence_records
    )

    openfda_artifacts = [
        record
        for record in getattr(snapshot, "source_artifacts", ()) or ()
        if str(record.get("source_type") or "") == "openfda_drug_label"
    ]
    openfda_provenance_ok = False
    if openfda_artifacts:
        openfda_provenance_ok = all(
            verify_production_artifact(artifact).get("valid")
            for artifact in openfda_artifacts
            if "tests/fixtures/" not in str(artifact.get("local_artifact_path") or "")
        ) or any(
            verify_production_artifact(artifact).get("valid")
            for artifact in openfda_artifacts
        )

    cdc_evidence = any(
        str(record.get("sourceType") or record.get("source_type") or "").startswith("cdc")
        or "cdc" in str(record.get("source_id") or "").lower()
        for record in evidence_records
    )
    fda_evidence = any(
        "fda" in str(record.get("source_id") or "").lower()
        for record in evidence_records
    )

    entity_groups_ok = bool(snapshot.entity_groups)
    test_cases_ok = bool(getattr(snapshot, "test_cases", ()))

    return {
        "fda_label": _checklist_item(
            status="complete" if openfda_provenance_ok else "pending",
            label="FDA Label",
            detail="Provenance",
        ),
        "cdc_guideline": _checklist_item(
            status="complete" if cdc_evidence else "not_applicable",
            label="CDC Guideline",
            detail="Provenance",
        ),
        "fda_guidance": _checklist_item(
            status="complete" if fda_evidence else "pending",
            label="FDA Guidance",
            detail="Provenance",
        ),
        "terminology": _checklist_item(
            status="complete" if entity_groups_ok else "pending",
            label="Terminology",
            detail="Normalized",
        ),
        "evidence": _checklist_item(
            status="complete" if evidence_complete else "pending",
            label="Evidence",
            detail="Complete",
        ),
        "clinical_review": _checklist_item(
            status="pending",
            label="Clinical Review",
            detail="Pending",
        ),
        "tests": _checklist_item(
            status="complete" if test_cases_ok else "pending",
            label="Tests",
            detail="Cases defined",
        ),
        "parallel_validation": _checklist_item(
            status="waiting",
            label="Parallel Validation",
            detail="Waiting",
        ),
    }


def build_candidate_knowledge_ops_panel(
    snapshot_id: str,
    *,
    criterion_id: str | None = None,
) -> dict[str, Any]:
    """Build Knowledge Ops checklist for candidate knowledge awaiting review."""
    snapshot = _load_snapshot(snapshot_id)
    if snapshot is None:
        raise FileNotFoundError(f"snapshot_not_found:{snapshot_id}")

    criteria = [
        record
        for record in snapshot.criteria
        if str(record.get("family") or record.get("finding_family") or "") == SUBSTANCE_RISK_FAMILY
    ]
    if criterion_id:
        criteria = [
            record
            for record in criteria
            if str(record.get("criterion_id") or record.get("id") or "") == criterion_id
        ]

    reviews_by_criterion = {
        str(record.get("criterion_id") or ""): record
        for record in getattr(snapshot, "knowledge_reviews", ()) or ()
    }

    candidates: list[dict[str, Any]] = []
    for criterion in criteria:
        crit_id = str(criterion.get("criterion_id") or criterion.get("id") or "")
        checklist = _build_review_checklist(snapshot, criterion)
        stored_review = reviews_by_criterion.get(crit_id) or {}
        candidates.append(
            {
                "criterion_id": crit_id,
                "criterion_version": criterion.get("version"),
                "status": criterion.get("status") or criterion.get("lifecycleStatus"),
                "review_status": stored_review.get("review_status") or "pending",
                "workflow_stage": stored_review.get("workflow_stage") or "knowledge_review",
                "approved_for_snapshot": bool(stored_review.get("approved_for_snapshot")),
                "knowledge_review_id": stored_review.get("review_id"),
                "title": (criterion.get("presentation") or {}).get("clinician", {}).get("title"),
                "checklist": checklist,
                "checklist_summary": {
                    key: value.get("status")
                    for key, value in checklist.items()
                },
                "actions": {
                    "approve_snapshot": bool(stored_review.get("approved_for_snapshot")),
                    "can_approve_snapshot": False,
                },
            }
        )

    return {
        "snapshot_id": snapshot_id,
        "snapshot_active": snapshot.is_active,
        "snapshot_review_status": snapshot.manifest.get("review_status"),
        "title": "Candidate Knowledge",
        "candidates": candidates,
        "workflow": [
            "evidence",
            "candidate",
            "knowledge_review",
            "approved",
            "snapshot",
            "parallel",
            "production",
        ],
        "generated_at": None,
    }
