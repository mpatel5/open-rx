"""Build merged governed clinical knowledge snapshots."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from backend.services.knowledge.catalog_importer import (
    import_contraindication_criteria,
    import_deprescribing_criteria,
    import_dose_override_criteria,
    import_geriatric_safety_criteria,
    import_guideline_optimizer_criteria,
    import_interaction_criteria,
    import_lactation_criteria,
)
from backend.services.knowledge.provenance_policy import stamp_proof_slice_criterion

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SNAPSHOT_ROOT = _REPO_ROOT / "data" / "knowledge_snapshots"
_PROOF_SNAPSHOTS = (
    "snap_2026_07_renal_v1",
    "snap_2026_07_interactions_v1",
    "snap_2026_07_contraindications_v1",
    "snap_2026_07_guideline_v1",
)

# Transitional: proof-slice IDs skipped during bulk catalog import to avoid duplicate
# clinical content. Target architecture uses lifecycle/supersession — not build priority.
_PROOF_CRITERION_IDS = {
    "crit_metformin_egfr30",
    "crit_warfarin_nsaid_bleeding",
    "crit_ace_inhibitor_pregnancy",
    "crit_thiazide_anuria",
}
_SKIP_DDI_PAIR_IDS = {"warfarin_nsaid_bleeding"}
_SKIP_CI_RULE_IDS = {
    "ace_inhibitor_pregnancy",
    "metformin_severe_renal",
    "thiazide_anuria",
}
_SKIP_GUIDELINE_RULE_IDS = {"hyperkalemia_raas_triple"}


def _load_proof_records() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    criteria: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    seen_criteria: set[str] = set()
    seen_evidence: set[str] = set()

    for snapshot_id in _PROOF_SNAPSHOTS:
        base = _SNAPSHOT_ROOT / "snapshots" / snapshot_id
        for path in sorted((base / "criteria").glob("*.json")):
            payload = json.loads(path.read_text())
            criterion_id = payload.get("id")
            if criterion_id in seen_criteria:
                continue
            seen_criteria.add(criterion_id)
            criteria.append(payload)
        for path in sorted((base / "evidence").glob("*.json")):
            payload = json.loads(path.read_text())
            evidence_id = payload.get("id")
            if evidence_id in seen_evidence:
                continue
            seen_evidence.add(evidence_id)
            evidence.append(payload)
    return criteria, evidence


def build_clinical_snapshot_v1(
    *,
    snapshot_id: str = "snap_2026_07_clinical_v1",
    output_root: Path | None = None,
) -> Path:
    """
    Assemble a transitional migration snapshot from proof slices and legacy catalog imports.

    This is NOT a production-eligible source-first snapshot. See
    docs/phase-1-source-first-migration-plan.md.
    """
    output_root = output_root or _SNAPSHOT_ROOT / "snapshots" / snapshot_id
    criteria_dir = output_root / "criteria"
    evidence_dir = output_root / "evidence"
    if output_root.exists():
        shutil.rmtree(output_root)
    criteria_dir.mkdir(parents=True)
    evidence_dir.mkdir(parents=True)

    proof_criteria, proof_evidence = _load_proof_records()
    for raw in proof_criteria:
        criterion = stamp_proof_slice_criterion(dict(raw))
        criterion["knowledgeSnapshotId"] = snapshot_id
        (criteria_dir / f"{criterion['id']}.json").write_text(
            json.dumps(criterion, indent=2) + "\n"
        )

    imported_ddi, imported_ddi_evidence = import_interaction_criteria(
        snapshot_id=snapshot_id,
        skip_pair_ids=_SKIP_DDI_PAIR_IDS,
    )
    imported_ci, imported_ci_evidence = import_contraindication_criteria(
        snapshot_id=snapshot_id,
        skip_rule_ids=_SKIP_CI_RULE_IDS,
    )
    imported_guideline, imported_guideline_evidence = import_guideline_optimizer_criteria(
        snapshot_id=snapshot_id,
        skip_rule_ids=_SKIP_GUIDELINE_RULE_IDS,
    )
    imported_deprescribing, imported_deprescribing_evidence = import_deprescribing_criteria(
        snapshot_id=snapshot_id,
    )
    imported_geriatric, imported_geriatric_evidence = import_geriatric_safety_criteria(
        snapshot_id=snapshot_id,
    )
    imported_lactation, imported_lactation_evidence = import_lactation_criteria(
        snapshot_id=snapshot_id,
    )
    imported_dose_override, imported_dose_override_evidence = import_dose_override_criteria(
        snapshot_id=snapshot_id,
    )

    existing_ids = {item["id"] for item in proof_criteria}
    existing_evidence_ids: set[str] = set()

    for criterion in [
        *imported_ddi,
        *imported_ci,
        *imported_guideline,
        *imported_deprescribing,
        *imported_geriatric,
        *imported_lactation,
        *imported_dose_override,
    ]:
        if criterion["id"] in existing_ids:
            continue
        (criteria_dir / f"{criterion['id']}.json").write_text(
            json.dumps(criterion, indent=2) + "\n"
        )
        existing_ids.add(criterion["id"])

    for record in [
        *proof_evidence,
        *imported_ddi_evidence,
        *imported_ci_evidence,
        *imported_guideline_evidence,
        *imported_deprescribing_evidence,
        *imported_geriatric_evidence,
        *imported_lactation_evidence,
        *imported_dose_override_evidence,
    ]:
        if record["id"] in existing_evidence_ids:
            continue
        (evidence_dir / f"{record['id']}.json").write_text(
            json.dumps(record, indent=2) + "\n"
        )
        existing_evidence_ids.add(record["id"])

    manifest = {
        "snapshot_id": snapshot_id,
        "snapshot_kind": "transitional_migration",
        "production_eligible": False,
        "active": True,
        "policy_snapshot_id": "clinical_policy_v1",
        "description": (
            "Transitional migration snapshot — proof slices and legacy catalog imports only. "
            "Not source-first production knowledge. Replace with source_extracted criteria "
            "from DailyMed, guideline, and MedlinePlus ingestion pipelines."
        ),
        "validation_status": "human_pharmacist_review",
        "promoted_at": "2026-07-20",
        "source": "DailyMed-aligned reference catalogs + proof vertical slices",
        "criterion_count": len(existing_ids),
        "evidence_count": len(existing_evidence_ids),
    }
    (output_root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return output_root


def main() -> None:
    path = build_clinical_snapshot_v1()
    manifest = json.loads((path / "manifest.json").read_text())
    print(f"Built {manifest['snapshot_id']} at {path}")
    print(f"  criteria: {manifest['criterion_count']}")
    print(f"  evidence: {manifest['evidence_count']}")


if __name__ == "__main__":
    main()
