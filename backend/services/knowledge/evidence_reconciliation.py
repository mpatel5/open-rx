"""Cross-source evidence reconciliation for governed findings."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

RECONCILIATION_GUIDELINE_ONLY = "guideline_only"
RECONCILIATION_DAILYMED_ONLY = "dailymed_only"
RECONCILIATION_BOTH_ALIGNED = "both_sources_aligned"
RECONCILIATION_COMPLEMENTARY = "sources_complementary"
RECONCILIATION_CONFLICTING = "sources_apparently_conflicting"
RECONCILIATION_INSUFFICIENT = "insufficient_evidence"


def _normalize_text(value: str | None) -> str:
    return " ".join(str(value or "").lower().split())


def _semantic_overlap(guideline_text: str, label_text: str) -> bool:
    guideline = _normalize_text(guideline_text)
    label = _normalize_text(label_text)
    if not guideline or not label:
        return False
    shared_tokens = {
        "bleeding",
        "risk",
        "anticoagulation",
        "anticoagulant",
        "nsaid",
        "nonsteroidal",
        "anti-inflammatory",
        "warfarin",
    }
    return any(token in guideline and token in label for token in shared_tokens)


def _semantic_conflict(guideline_semantics: list[str], label_text: str) -> bool:
    label = _normalize_text(label_text)
    if "contraindicated" in guideline_semantics and "increases the risk" in label:
        return False
    if "avoid" in guideline_semantics and "contraindicated" in label:
        return True
    if "requires_evaluation" in guideline_semantics and "must discontinue" in label:
        return True
    return False


def reconcile_guideline_and_dailymed_evidence(
    *,
    guideline_record: dict[str, Any] | None,
    dailymed_records: list[dict[str, Any]],
    guideline_semantics: list[str] | None = None,
) -> dict[str, Any]:
    """Produce a generic reconciliation result without upgrading clinical claims."""
    guideline_semantics = guideline_semantics or []
    if guideline_record is None and not dailymed_records:
        return {
            "reconciliationStatus": RECONCILIATION_INSUFFICIENT,
            "guidelineEvidencePresent": False,
            "dailymedEvidencePresent": False,
            "canonicalFindingStrategy": "none",
        }
    if guideline_record and not dailymed_records:
        return {
            "reconciliationStatus": RECONCILIATION_GUIDELINE_ONLY,
            "guidelineEvidencePresent": True,
            "dailymedEvidencePresent": False,
            "canonicalFindingStrategy": "guideline_primary",
        }
    if not guideline_record and dailymed_records:
        return {
            "reconciliationStatus": RECONCILIATION_DAILYMED_ONLY,
            "guidelineEvidencePresent": False,
            "dailymedEvidencePresent": True,
            "canonicalFindingStrategy": "dailymed_primary",
        }

    guideline_text = str(guideline_record.get("excerpt") or "")
    overlaps = [
        record
        for record in dailymed_records
        if _semantic_overlap(guideline_text, str(record.get("excerpt") or ""))
    ]
    conflicts = [
        record
        for record in dailymed_records
        if _semantic_conflict(guideline_semantics, str(record.get("excerpt") or ""))
    ]
    if conflicts:
        status = RECONCILIATION_CONFLICTING
    elif overlaps:
        status = RECONCILIATION_BOTH_ALIGNED
    else:
        status = RECONCILIATION_COMPLEMENTARY

    return {
        "reconciliationStatus": status,
        "guidelineEvidencePresent": True,
        "dailymedEvidencePresent": True,
        "canonicalFindingStrategy": "single_finding_multiple_evidence_records",
        "alignedDailymedEvidenceIds": [record.get("id") for record in overlaps or dailymed_records],
        "conflictingDailymedEvidenceIds": [record.get("id") for record in conflicts],
    }


def load_dailymed_evidence_for_criteria(
    criterion_ids: list[str],
    *,
    snapshot_id: str,
    snapshot_root: Path | None = None,
) -> list[dict[str, Any]]:
    from pathlib import Path as _Path

    root = snapshot_root or _Path(__file__).resolve().parents[3] / "data" / "knowledge_snapshots"
    evidence: list[dict[str, Any]] = []
    for criterion_id in criterion_ids:
        criterion_path = root / "snapshots" / snapshot_id / "criteria" / f"{criterion_id}.json"
        if not criterion_path.exists():
            continue
        criterion = json.loads(criterion_path.read_text())
        for evidence_id in criterion.get("evidenceIds") or []:
            evidence_path = root / "snapshots" / snapshot_id / "evidence" / f"{evidence_id}.json"
            if evidence_path.exists():
                record = json.loads(evidence_path.read_text())
                record["relatedCriterionId"] = criterion_id
                record["sourceType"] = record.get("sourceType") or "dailymed_label"
                evidence.append(record)
    return evidence
