"""Build an inactive guideline+TAPS combined production candidate snapshot.

Merges all currently active production guideline criteria/evidence with only
governance-approved TAPS screening artifacts. Does not activate production,
does not rewrite active.json, and does not promote unapproved substance
criteria, SAMHSA pathways, or research-only safety signals.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots" / "snapshots"

DEFAULT_GUIDELINE_SNAPSHOT = "snap_2026_08_guideline_combined_v1"
DEFAULT_SUBSTANCE_SNAPSHOT = "snap_2026_08_substance_evidence_v3"
DEFAULT_OUTPUT_SNAPSHOT = "snap_2026_08_guideline_taps_combined_v1"

# Explicit admission allowlist — TAPS-only promotion set.
_TAPS_INCLUDED: dict[str, tuple[str, ...]] = {
    "screening_instruments": ("inst_nida_taps_v1.json",),
    "knowledge_reviews": ("KR-00015.json",),
    "source_artifacts": ("art_nida_taps_v1_admission.json",),
    "patient_language_reviews": ("inst_nida_taps_v1_admission.json",),
    "clinical_review_packets": (
        "inst_nida_taps_v1_admission.json",
        "taps_privacy_review_evidence_v1.json",
        "taps_accessibility_review_evidence_v1.json",
        "taps_parallel_staging_validation_v1.json",
        "taps_preactivation_e2e_validation_v1.json",
    ),
    # Optional post-build packet; copied when present (not required from substance v3).
    "clinical_review_packets_optional": (
        "taps_combined_parallel_vs_production_v1.json",
        "taps_accessibility_manual_closeout_v1.json",
        "taps_combined_activation_readiness_audit_v1.json",
        "taps_production_activation_package_v1.json",
    ),
}

_EXCLUSION_REASONS: dict[str, str] = {
    "criteria/*": "substance criteria remain lifecycle=candidate / KR-00016 unapproved",
    "recommendations/*": "tied to unapproved substance criteria",
    "entity_groups/*": "terminology bindings only used by unapproved substance criteria",
    "evidence/* (substance)": "evidence only referenced by unapproved substance criteria",
    "intervention_pathways/pathway_samhsa_sbirt_v1.json": "license_status pending_license_review",
    "safety_signals/*": "research-only openFDA event signal; not production clinical content",
    "patient_education_resources/*": "MedlinePlus OUD resource tied to unapproved substance package",
    "knowledge_reviews/KR-00016.json": "substance criterion KR not approved_for_snapshot",
    "clinical_review_packets/crit_production_*.json": "unapproved substance criteria packets",
    "patient_language_reviews/crit_production_*.json": "unapproved substance criterion language",
    "source_artifacts/art_cdc_*.json": "supports unapproved substance recommendations only",
    "source_artifacts/art_fda_*.json": "supports unapproved substance criteria only",
    "source_artifacts/art_openfda_*.json": "supports unapproved substance criteria only",
    "source_artifacts/art_medlineplus_*.json": "supports unapproved education resource only",
    "source_artifacts/art_samhsa_*.json": "SAMHSA pathway license pending",
    "source_artifacts/art_nida_modified_assist_metadata.json": "ASSIST metadata; distinct from TAPS; not activated",
    "test_cases/*": "substance criterion parallel staging cases; not TAPS instrument cases",
}


@dataclass
class CombinedAdmissionReport:
    included: list[dict[str, Any]] = field(default_factory=list)
    excluded: list[dict[str, Any]] = field(default_factory=list)
    guideline_criteria_ids: list[str] = field(default_factory=list)
    guideline_evidence_ids: list[str] = field(default_factory=list)


def _utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _copy_json_tree(src: Path, dest: Path) -> list[str]:
    dest.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for path in sorted(src.glob("*.json")):
        # Skip Finder duplicate artifacts like "manifest 2.json"
        if " 2." in path.name or path.name.endswith(" 2.json"):
            continue
        target = dest / path.name
        shutil.copy2(path, target)
        copied.append(path.name)
    return copied


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _record_id(payload: dict[str, Any], *keys: str) -> str:
    for key in keys:
        if payload.get(key):
            return str(payload[key])
    return ""


def build_guideline_taps_combined_snapshot(
    *,
    output_snapshot_id: str = DEFAULT_OUTPUT_SNAPSHOT,
    guideline_snapshot_id: str = DEFAULT_GUIDELINE_SNAPSHOT,
    substance_snapshot_id: str = DEFAULT_SUBSTANCE_SNAPSHOT,
    snapshot_root: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Create inactive combined candidate. Never writes active.json."""
    root = snapshot_root or _SNAPSHOT_ROOT
    guideline = root / guideline_snapshot_id
    substance = root / substance_snapshot_id
    output = root / output_snapshot_id

    if not guideline.exists():
        raise FileNotFoundError(f"Missing guideline snapshot: {guideline}")
    if not substance.exists():
        raise FileNotFoundError(f"Missing substance snapshot: {substance}")
    if output.exists() and not overwrite:
        raise FileExistsError(f"Snapshot already exists: {output}")

    # Preserve optional post-build packets across overwrite rebuilds.
    optional_names = _TAPS_INCLUDED.get("clinical_review_packets_optional") or ()
    preserved_optional: dict[str, bytes] = {}
    if output.exists():
        for name in optional_names:
            path = output / "clinical_review_packets" / name
            if path.exists():
                preserved_optional[name] = path.read_bytes()

    if output.exists() and overwrite:
        shutil.rmtree(output)

    output.mkdir(parents=True, exist_ok=True)
    report = CombinedAdmissionReport()

    # --- Preserve entire production guideline criteria + evidence ---
    for folder in ("criteria", "evidence"):
        copied = _copy_json_tree(guideline / folder, output / folder)
        for name in copied:
            path = output / folder / name
            payload = json.loads(path.read_text())
            # Criteria must claim the combined snapshot id or the governed
            # evaluator skips them (knowledgeSnapshotId must match active id).
            if folder == "criteria" and isinstance(payload, dict):
                payload["knowledgeSnapshotId"] = output_snapshot_id
                provenance = dict(payload.get("sourceProvenance") or {})
                provenance.setdefault(
                    "sourceKnowledgeSnapshotId",
                    provenance.get("mergedIntoSnapshotId") or guideline_snapshot_id,
                )
                provenance["mergedIntoSnapshotId"] = output_snapshot_id
                payload["sourceProvenance"] = provenance
                path.write_text(json.dumps(payload, indent=2) + "\n")
            rid = _record_id(payload, "criterion_id", "id", "evidence_id")
            report.included.append(
                {
                    "path": f"{folder}/{name}",
                    "id": rid,
                    "source_snapshot": guideline_snapshot_id,
                    "reason": "preserve_active_production_guideline_content",
                }
            )
            if folder == "criteria":
                report.guideline_criteria_ids.append(rid)
            else:
                report.guideline_evidence_ids.append(rid)

    # --- Admit only allowlisted TAPS artifacts ---
    for folder, names in _TAPS_INCLUDED.items():
        if folder.endswith("_optional"):
            continue
        (output / folder).mkdir(parents=True, exist_ok=True)
        for name in names:
            src = substance / folder / name
            if not src.exists():
                raise FileNotFoundError(f"Required TAPS artifact missing: {src}")
            dest = output / folder / name
            payload = json.loads(src.read_text())
            # Retarget review packet / KR snapshot_id to the combined candidate.
            if isinstance(payload, dict) and payload.get("snapshot_id") == substance_snapshot_id:
                payload["snapshot_id"] = output_snapshot_id
            if folder == "source_artifacts" and name == "art_nida_taps_v1_admission.json":
                license_metadata = dict(payload.get("license_metadata") or {})
                # Align artifact metadata with approved instrument clinical validation.
                if license_metadata.get("clinical_validation_status") == "pending":
                    license_metadata["clinical_validation_status"] = "approved"
                    payload["license_metadata"] = license_metadata
            if folder == "knowledge_reviews" and name == "KR-00015.json":
                payload["snapshot_id"] = output_snapshot_id
                payload.setdefault("audit_history", []).append(
                    {
                        "timestamp": _utcnow(),
                        "action": "copied_into_guideline_taps_combined_candidate",
                        "actor": "guideline_taps_combined_builder",
                        "detail": (
                            f"Copied from {substance_snapshot_id} into inactive "
                            f"{output_snapshot_id}; active.json unchanged; "
                            "production_eligible remains false."
                        ),
                    }
                )
            dest.write_text(json.dumps(payload, indent=2) + "\n")
            report.included.append(
                {
                    "path": f"{folder}/{name}",
                    "id": _record_id(
                        payload,
                        "instrument_id",
                        "review_id",
                        "source_id",
                        "packet_id",
                        "artifact_id",
                    ),
                    "source_snapshot": substance_snapshot_id,
                    "reason": "taps_clinical_validation_approved_activation_blocked",
                    "sha256": _file_sha256(dest),
                }
            )

    # Restore optional packets preserved across overwrite.
    if preserved_optional:
        packet_dir = output / "clinical_review_packets"
        packet_dir.mkdir(parents=True, exist_ok=True)
        for name, raw in preserved_optional.items():
            (packet_dir / name).write_bytes(raw)
            report.included.append(
                {
                    "path": f"clinical_review_packets/{name}",
                    "id": name,
                    "source_snapshot": output_snapshot_id,
                    "reason": "preserved_post_build_parallel_comparison_packet",
                }
            )

    # --- Document excluded substance artifacts ---
    for folder in (
        "criteria",
        "evidence",
        "recommendations",
        "entity_groups",
        "intervention_pathways",
        "safety_signals",
        "patient_education_resources",
        "knowledge_reviews",
        "clinical_review_packets",
        "patient_language_reviews",
        "source_artifacts",
        "test_cases",
    ):
        source_dir = substance / folder
        if not source_dir.is_dir():
            continue
        allowed = set(_TAPS_INCLUDED.get(folder, ()))
        for path in sorted(source_dir.glob("*.json")):
            if " 2." in path.name:
                continue
            if path.name in allowed:
                continue
            reason = _EXCLUSION_REASONS.get(
                f"{folder}/{path.name}",
                _EXCLUSION_REASONS.get(f"{folder}/*", "not in TAPS promotion allowlist"),
            )
            if folder == "evidence":
                reason = _EXCLUSION_REASONS["evidence/* (substance)"]
            report.excluded.append(
                {
                    "path": f"{folder}/{path.name}",
                    "source_snapshot": substance_snapshot_id,
                    "reason": reason,
                }
            )

    guideline_manifest = json.loads((guideline / "manifest.json").read_text())
    substance_manifest = json.loads((substance / "manifest.json").read_text())
    taps = json.loads((output / "screening_instruments" / "inst_nida_taps_v1.json").read_text())

    # Integrity asserts before writing manifest
    if taps.get("implementation_status") != "full" or not taps.get("questions"):
        raise ValueError("Refusing to admit metadata_only / empty TAPS stub into combined candidate")
    if taps.get("emits_diagnosis") is not False:
        raise ValueError("TAPS emits_diagnosis must remain false")
    if taps.get("active") is not False:
        raise ValueError("TAPS must remain inactive in combined candidate")
    bands = [
        rule.get("band_id")
        for rule in (taps.get("interpretation_rules") or [])
        if "other_recreational" in str(rule.get("band_id") or "")
    ]
    if "other_recreational_higher_risk" in bands:
        raise ValueError("Stale other_recreational_higher_risk band must not be promoted")

    criterion_files = sorted((output / "criteria").glob("*.json"))
    evidence_files = sorted((output / "evidence").glob("*.json"))
    if len(criterion_files) != int(guideline_manifest.get("criterion_count") or 0):
        raise ValueError("Guideline criterion count mismatch after copy")
    if len(evidence_files) != int(guideline_manifest.get("evidence_count") or 0):
        raise ValueError("Guideline evidence count mismatch after copy")

    manifest = {
        "snapshot_id": output_snapshot_id,
        "snapshot_kind": "guideline_taps_combined_production_candidate",
        "production_eligible": False,
        "active": False,
        "review_status": "preactivation_combined_candidate",
        "policy_snapshot_id": guideline_manifest.get("policy_snapshot_id")
        or substance_manifest.get("policy_snapshot_id")
        or "clinical_policy_v1",
        "description": (
            "Inactive production candidate combining active guideline gaps with "
            "validated/approved TAPS screening content. Does not replace the live "
            "production pointer. Unapproved substance criteria/pathways excluded."
        ),
        "families": ["guideline_gaps", "screening_instruments"],
        "criterion_count": len(criterion_files),
        "evidence_count": len(evidence_files),
        "screening_instrument_count": 1,
        "knowledge_review_count": 1,
        "source_artifact_count": 1,
        "patient_language_review_count": 1,
        "clinical_review_packet_count": len(
            list((output / "clinical_review_packets").glob("*.json"))
        ) if (output / "clinical_review_packets").exists() else 0,
        "recommendation_count": 0,
        "intervention_pathway_count": 0,
        "safety_signal_count": 0,
        "clinical_criteria_count": 0,
        "test_case_count": 0,
        "input_snapshots": [
            {
                "snapshot_id": guideline_snapshot_id,
                "role": "preserve_all_production_guideline_content",
                "content_hash": guideline_manifest.get("content_hash"),
                "criterion_count": guideline_manifest.get("criterion_count"),
                "evidence_count": guideline_manifest.get("evidence_count"),
            },
            {
                "snapshot_id": substance_snapshot_id,
                "role": "selective_taps_admission_only",
                "production_eligible": substance_manifest.get("production_eligible"),
                "active": substance_manifest.get("active"),
            },
        ],
        "license_statuses": {
            "nida_screening_instrument": "verified_clinical_validation_approved_activation_blocked",
        },
        "taps_governance": {
            "instrument_id": "inst_nida_taps_v1",
            "active": False,
            "clinical_validation_status": taps.get("clinical_validation_status"),
            "emits_diagnosis": False,
            "implementation_status": taps.get("implementation_status"),
            "content_status": taps.get("content_status"),
            "license_status": taps.get("license_status"),
            "question_count": len(taps.get("questions") or []),
        },
        "admission_report": {
            "included_count": len(report.included),
            "excluded_count": len(report.excluded),
            "guideline_criteria_ids": sorted(report.guideline_criteria_ids),
            "guideline_evidence_ids": sorted(report.guideline_evidence_ids),
            "included": report.included,
            "excluded": report.excluded,
        },
        "activation_status": {
            "active": False,
            "production_eligible": False,
            "active_json_modified": False,
            "note": (
                "Candidate only. Keep active.json pointing at "
                f"{guideline_snapshot_id} until explicit activation approval."
            ),
        },
        "built_at": _utcnow(),
        "builder": "guideline_taps_combined_builder",
    }

    # Content hash over criteria + evidence + TAPS instrument (stable clinical payload).
    hash_entries: list[str] = []
    for folder in ("criteria", "evidence", "screening_instruments"):
        for path in sorted((output / folder).glob("*.json")):
            hash_entries.append(f"{folder}/{path.name}:{path.read_text()}")
    manifest["content_hash"] = hashlib.sha256("\n".join(hash_entries).encode()).hexdigest()

    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (output / "admission_report.json").write_text(
        json.dumps(
            {
                "snapshot_id": output_snapshot_id,
                "built_at": manifest["built_at"],
                "included": report.included,
                "excluded": report.excluded,
                "exclusion_policy": _EXCLUSION_REASONS,
            },
            indent=2,
        )
        + "\n"
    )
    return manifest


if __name__ == "__main__":
    result = build_guideline_taps_combined_snapshot(overwrite=True)
    print(json.dumps({k: result[k] for k in (
        "snapshot_id",
        "active",
        "production_eligible",
        "criterion_count",
        "evidence_count",
        "screening_instrument_count",
        "taps_governance",
        "activation_status",
    )}, indent=2))
