"""Merge validated DailyMed source-extracted snapshots into one production candidate."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.services.knowledge.provenance_policy import (
    PROVENANCE_LEGACY_MIGRATED,
    PROVENANCE_MANUAL_TEST,
    PROVENANCE_SOURCE_EXTRACTED,
    has_complete_source_provenance,
    is_production_eligible_criterion,
)
from backend.services.knowledge.ingestion.validation import (
    normalize_section_text,
    validate_normalized_codes,
    validate_schema,
    validate_source_span_in_section,
    validate_unit,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots"

_APPROVED_LIFECYCLE = {"active"}
_DOMAIN_BY_TYPE = {
    "renal_contraindication": "renal",
    "renal_dose_adjustment": "renal",
    "drug_interaction": "drug_interaction",
    "contraindication": "contraindication",
}


@dataclass
class MergeAdmissionReport:
    admitted: list[dict[str, Any]] = field(default_factory=list)
    admitted_evidence: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    duplicates: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    admitted_by_domain: dict[str, int] = field(default_factory=dict)


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _manifest_hash_payload(manifest_path: Path) -> str:
    manifest = json.loads(manifest_path.read_text())
    if isinstance(manifest, dict):
        manifest = dict(manifest)
        manifest.pop("snapshot_content_hash", None)
    return _canonical_json(manifest)


def snapshot_content_hash(snapshot_id: str, *, snapshot_root: Path | None = None) -> str:
    root = snapshot_root or _SNAPSHOT_ROOT
    base = root / "snapshots" / snapshot_id
    if not base.exists():
        raise FileNotFoundError(f"Snapshot {snapshot_id!r} not found at {base}.")

    entries: list[str] = []
    manifest_path = base / "manifest.json"
    if manifest_path.exists():
        entries.append(f"manifest:{_manifest_hash_payload(manifest_path)}")
    for folder in ("criteria", "evidence"):
        target = base / folder
        if not target.is_dir():
            continue
        for path in sorted(target.glob("*.json")):
            entries.append(f"{folder}/{path.name}:{path.read_text()}")
    digest = hashlib.sha256("\n".join(entries).encode()).hexdigest()
    return digest


def _load_snapshot_bundle(snapshot_id: str, *, snapshot_root: Path | None = None) -> dict[str, Any]:
    root = snapshot_root or _SNAPSHOT_ROOT
    base = root / "snapshots" / snapshot_id
    manifest_path = base / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Snapshot {snapshot_id!r} is missing manifest.json.")
    manifest = json.loads(manifest_path.read_text())
    criteria = [
        json.loads(path.read_text())
        for path in sorted((base / "criteria").glob("*.json"))
    ]
    evidence = [
        json.loads(path.read_text())
        for path in sorted((base / "evidence").glob("*.json"))
    ]
    return {
        "snapshot_id": snapshot_id,
        "manifest": manifest,
        "criteria": criteria,
        "evidence": evidence,
        "content_hash": snapshot_content_hash(snapshot_id, snapshot_root=root),
    }


def _reject(
    report: MergeAdmissionReport,
    *,
    criterion: dict[str, Any],
    source_snapshot_id: str,
    reason: str,
) -> None:
    report.rejected.append({
        "criterion_id": criterion.get("id"),
        "source_snapshot_id": source_snapshot_id,
        "reason": reason,
    })


def _revalidate_source_span(
    criterion: dict[str, Any],
    evidence_by_id: dict[str, dict[str, Any]],
) -> tuple[bool, str | None]:
    provenance = criterion.get("sourceProvenance") or {}
    original = str(provenance.get("sourceSpanOriginal") or provenance.get("sourceSpan") or "")
    normalized = str(provenance.get("sourceSpanNormalized") or provenance.get("sourceSpan") or "")
    original_norm = normalize_section_text(original)
    normalized_norm = normalize_section_text(normalized)
    if original_norm and normalized_norm and original_norm not in normalized_norm and normalized_norm not in original_norm:
        return False, "source_span_inconsistent"

    section_text_parts = []
    for evidence_id in criterion.get("evidenceIds") or []:
        record = evidence_by_id.get(evidence_id)
        if record and record.get("excerpt"):
            section_text_parts.append(str(record["excerpt"]))
    if not section_text_parts:
        section_text_parts.append(original)
    section_text = "\n".join(section_text_parts)
    return validate_source_span_in_section(
        source_span_original=original,
        source_span_normalized=normalized,
        section_text=section_text,
    )


def _revalidate_criterion(
    criterion: dict[str, Any],
    evidence_by_id: dict[str, dict[str, Any]],
) -> tuple[bool, str]:
    if criterion.get("provenanceClassification") != PROVENANCE_SOURCE_EXTRACTED:
        return False, "not_source_extracted"
    if criterion.get("provenanceClassification") in {PROVENANCE_LEGACY_MIGRATED, PROVENANCE_MANUAL_TEST}:
        return False, "legacy_or_test_provenance"
    if criterion.get("compatibilityBridge"):
        return False, "compatibility_bridge"
    if criterion.get("lifecycleStatus") not in _APPROVED_LIFECYCLE:
        return False, "lifecycle_not_approved"
    if not has_complete_source_provenance(criterion):
        return False, "incomplete_source_provenance"
    if not is_production_eligible_criterion(criterion):
        return False, "not_production_eligible"

    for validator in (validate_schema, validate_normalized_codes, validate_unit):
        ok, reason = validator(criterion)
        if not ok:
            return False, reason or "schema_validation_failed"

    span_ok, span_reason = _revalidate_source_span(criterion, evidence_by_id)
    if not span_ok:
        return False, span_reason or "source_span_revalidation_failed"
    if criterion.get("sourceFidelityValidated") is False:
        return False, "source_fidelity_not_validated"
    return True, "admitted"


def _criterion_conflict_key(criterion: dict[str, Any]) -> tuple[str, ...]:
    subject_codes = tuple(
        sorted(
            f"{item.get('system')}:{item.get('code')}"
            for item in criterion.get("subjectCodes") or []
            if item.get("code")
        )
    )
    object_codes = tuple(
        sorted(
            f"{item.get('system')}:{item.get('code')}"
            for item in criterion.get("objectCodes") or []
            if item.get("code")
        )
    )
    return (
        str(criterion.get("criterionType") or ""),
        str(criterion.get("matchedCondition") or criterion.get("triggerId") or ""),
        subject_codes,
        object_codes,
        _canonical_json(criterion.get("applicability") or {}),
    )


def _domain_for_criterion(criterion: dict[str, Any]) -> str:
    return _DOMAIN_BY_TYPE.get(str(criterion.get("criterionType") or ""), "other")


def merge_dailymed_source_snapshots(
    *,
    output_snapshot_id: str,
    input_snapshot_ids: list[str],
    description: str,
    output_root: Path | None = None,
    snapshot_root: Path | None = None,
    mark_active: bool = False,
) -> tuple[Path, MergeAdmissionReport]:
    """
    Merge validated source_extracted DailyMed snapshots into one inactive production candidate.

    Does not read transitional catalogs or proof-slice JSON files.
    """
    if not input_snapshot_ids:
        raise ValueError("At least one input snapshot id is required.")

    root = snapshot_root or _SNAPSHOT_ROOT
    report = MergeAdmissionReport()
    admitted_by_id: dict[str, dict[str, Any]] = {}
    admitted_evidence_by_id: dict[str, dict[str, Any]] = {}
    conflict_index: dict[tuple[str, ...], str] = {}

    input_records = []
    for snapshot_id in input_snapshot_ids:
        input_records.append(_load_snapshot_bundle(snapshot_id, snapshot_root=root))

    for bundle in input_records:
        source_snapshot_id = bundle["snapshot_id"]
        evidence_by_id = {item["id"]: item for item in bundle["evidence"] if item.get("id")}
        for criterion in bundle["criteria"]:
            criterion_id = str(criterion.get("id") or "")
            ok, reason = _revalidate_criterion(criterion, evidence_by_id)
            if not ok:
                _reject(
                    report,
                    criterion=criterion,
                    source_snapshot_id=source_snapshot_id,
                    reason=reason,
                )
                continue

            if criterion_id in admitted_by_id:
                report.duplicates.append({
                    "criterion_id": criterion_id,
                    "existing_source_snapshot_id": admitted_by_id[criterion_id]["sourceProvenance"].get(
                        "sourceKnowledgeSnapshotId"
                    ),
                    "duplicate_source_snapshot_id": source_snapshot_id,
                    "resolution": "rejected_duplicate_id",
                })
                _reject(
                    report,
                    criterion=criterion,
                    source_snapshot_id=source_snapshot_id,
                    reason="duplicate_criterion_id",
                )
                continue

            conflict_key = _criterion_conflict_key(criterion)
            if conflict_key in conflict_index:
                existing_id = conflict_index[conflict_key]
                report.conflicts.append({
                    "existing_criterion_id": existing_id,
                    "conflicting_criterion_id": criterion_id,
                    "existing_source_snapshot_id": admitted_by_id[existing_id]["sourceProvenance"].get(
                        "sourceKnowledgeSnapshotId"
                    ),
                    "conflicting_source_snapshot_id": source_snapshot_id,
                    "resolution": "rejected_conflicting_criterion",
                })
                _reject(
                    report,
                    criterion=criterion,
                    source_snapshot_id=source_snapshot_id,
                    reason="conflicting_criterion",
                )
                continue

            missing_evidence = [
                evidence_id
                for evidence_id in (criterion.get("evidenceIds") or [])
                if evidence_id not in evidence_by_id
            ]
            if missing_evidence:
                _reject(
                    report,
                    criterion=criterion,
                    source_snapshot_id=source_snapshot_id,
                    reason=f"missing_evidence:{','.join(missing_evidence)}",
                )
                continue

            merged = json.loads(json.dumps(criterion))
            provenance = dict(merged.get("sourceProvenance") or {})
            provenance["sourceKnowledgeSnapshotId"] = source_snapshot_id
            provenance["mergedIntoSnapshotId"] = output_snapshot_id
            merged["sourceProvenance"] = provenance
            merged["knowledgeSnapshotId"] = output_snapshot_id
            merged["supersedes"] = []
            merged["supersededBy"] = None
            admitted_by_id[criterion_id] = merged
            conflict_index[conflict_key] = criterion_id

            for evidence_id in merged.get("evidenceIds") or []:
                admitted_evidence_by_id[evidence_id] = evidence_by_id[evidence_id]

    if not admitted_by_id:
        raise ValueError("No criteria admitted into merged snapshot.")

    report.admitted = [admitted_by_id[item] for item in sorted(admitted_by_id)]
    report.admitted_evidence = [
        admitted_evidence_by_id[item]
        for item in sorted(admitted_evidence_by_id)
    ]
    for criterion in report.admitted:
        domain = _domain_for_criterion(criterion)
        report.admitted_by_domain[domain] = report.admitted_by_domain.get(domain, 0) + 1

    output_root = output_root or root / "snapshots" / output_snapshot_id
    if output_root.exists():
        shutil.rmtree(output_root)
    criteria_dir = output_root / "criteria"
    evidence_dir = output_root / "evidence"
    criteria_dir.mkdir(parents=True)
    evidence_dir.mkdir(parents=True)

    for criterion in report.admitted:
        (criteria_dir / f"{criterion['id']}.json").write_text(
            json.dumps(criterion, indent=2) + "\n"
        )
    for record in report.admitted_evidence:
        (evidence_dir / f"{record['id']}.json").write_text(
            json.dumps(record, indent=2) + "\n"
        )

    manifest = {
        "snapshot_id": output_snapshot_id,
        "snapshot_kind": "source_extracted_production_combined",
        "production_eligible": True,
        "active": mark_active,
        "policy_snapshot_id": "clinical_policy_v1",
        "description": description,
        "validation_status": "source_span_revalidated",
        "source": "DailyMed SPL merged ingestion pipeline",
        "criterion_count": len(report.admitted),
        "evidence_count": len(report.admitted_evidence),
        "input_snapshots": [
            {
                "snapshot_id": item["snapshot_id"],
                "content_hash": item["content_hash"],
                "criterion_count": len(item["criteria"]),
                "evidence_count": len(item["evidence"]),
            }
            for item in input_records
        ],
        "admission_report": {
            "admitted_by_domain": report.admitted_by_domain,
            "rejected": report.rejected,
            "duplicates": report.duplicates,
            "conflicts": report.conflicts,
        },
    }
    manifest["content_hash"] = hashlib.sha256(
        _canonical_json({
            "criteria_ids": [item["id"] for item in report.admitted],
            "evidence_ids": [item["id"] for item in report.admitted_evidence],
            "input_snapshots": manifest["input_snapshots"],
        }).encode()
    ).hexdigest()
    (output_root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return output_root, report
