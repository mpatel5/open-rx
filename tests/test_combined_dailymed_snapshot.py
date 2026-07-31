"""Tests for merged DailyMed source-extracted production-candidate snapshot."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from backend.services.knowledge import snapshot as snapshot_module
from backend.services.knowledge.combined_snapshot_builder import (
    merge_dailymed_source_snapshots,
    snapshot_content_hash,
)
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.ingestion.condition_terminology import (
    list_terminology_concept_ids,
    normalize_source_token,
    terminology_version,
)
from backend.services.knowledge.ingestion.patient_fact_binding import bind_concept_to_patient_facts
from backend.services.knowledge.provenance_policy import PROVENANCE_LEGACY_MIGRATED
from backend.services.knowledge.snapshot import deactivate_knowledge_snapshot

COMBINED_SNAPSHOT_ID = "snap_2026_08_dailymed_combined_v1"
INPUT_SNAPSHOTS = (
    "snap_2026_08_dailymed_v1",
    "snap_2026_08_dailymed_ddi_v1",
    "snap_2026_08_dailymed_ci_v1",
)


@pytest.fixture
def merged_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    for snapshot_id in INPUT_SNAPSHOTS:
        source = Path(__file__).resolve().parents[1] / "data" / "knowledge_snapshots" / "snapshots" / snapshot_id
        target = tmp_path / "snapshots" / snapshot_id
        if not source.exists():
            pytest.skip(f"Missing input snapshot {snapshot_id}")
        _copy_tree(source, target)

    output, report = merge_dailymed_source_snapshots(
        output_snapshot_id=COMBINED_SNAPSHOT_ID,
        input_snapshot_ids=list(INPUT_SNAPSHOTS),
        description="Merged DailyMed source-extracted production candidate",
        snapshot_root=tmp_path,
        mark_active=False,
    )
    monkeypatch.setattr("backend.services.knowledge.snapshot._SNAPSHOT_ROOT", tmp_path)
    return output, report


def _copy_tree(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)


def test_deterministic_rebuild_produces_same_content_hash(merged_snapshot, tmp_path, monkeypatch):
    _output, _report = merged_snapshot
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    first_hash = snapshot_content_hash(COMBINED_SNAPSHOT_ID, snapshot_root=tmp_path)
    shutil.rmtree(tmp_path / "snapshots" / COMBINED_SNAPSHOT_ID)
    merge_dailymed_source_snapshots(
        output_snapshot_id=COMBINED_SNAPSHOT_ID,
        input_snapshot_ids=list(INPUT_SNAPSHOTS),
        description="Merged DailyMed source-extracted production candidate",
        snapshot_root=tmp_path,
        mark_active=False,
    )
    second_hash = snapshot_content_hash(COMBINED_SNAPSHOT_ID, snapshot_root=tmp_path)
    assert first_hash == second_hash


def test_merge_does_not_read_transitional_catalogs():
    source = (
        Path(__file__).resolve().parents[1]
        / "backend"
        / "services"
        / "knowledge"
        / "combined_snapshot_builder.py"
    ).read_text(encoding="utf-8")
    assert "catalog_importer" not in source
    assert "data/reference" not in source


def test_legacy_migrated_criterion_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    source = Path(__file__).resolve().parents[1] / "data" / "knowledge_snapshots" / "snapshots" / INPUT_SNAPSHOTS[0]
    target = tmp_path / "snapshots" / INPUT_SNAPSHOTS[0]
    _copy_tree(source, target)
    criterion_path = target / "criteria" / "crit_src_dosage_and_administration_egfr_<_30_6809_fixture-.json"
    payload = json.loads(criterion_path.read_text())
    payload["provenanceClassification"] = PROVENANCE_LEGACY_MIGRATED
    criterion_path.write_text(json.dumps(payload, indent=2) + "\n")

    _output, report = merge_dailymed_source_snapshots(
        output_snapshot_id=COMBINED_SNAPSHOT_ID,
        input_snapshot_ids=[INPUT_SNAPSHOTS[0]],
        description="legacy rejection test",
        snapshot_root=tmp_path,
        mark_active=False,
    )
    assert any(item["reason"] == "not_source_extracted" for item in report.rejected)


def test_duplicate_id_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    source = Path(__file__).resolve().parents[1] / "data" / "knowledge_snapshots" / "snapshots" / INPUT_SNAPSHOTS[0]
    for index, snapshot_id in enumerate([INPUT_SNAPSHOTS[0], "snap_dup_copy"]):
        target = tmp_path / "snapshots" / (snapshot_id if index == 0 else "snap_dup_copy")
        _copy_tree(source, target)
        if index == 1:
            manifest = json.loads((target / "manifest.json").read_text())
            manifest["snapshot_id"] = "snap_dup_copy"
            (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    _output, report = merge_dailymed_source_snapshots(
        output_snapshot_id=COMBINED_SNAPSHOT_ID,
        input_snapshot_ids=[INPUT_SNAPSHOTS[0], "snap_dup_copy"],
        description="duplicate rejection test",
        snapshot_root=tmp_path,
        mark_active=False,
    )
    assert report.duplicates
    assert any(item["reason"] == "duplicate_criterion_id" for item in report.rejected)


def test_source_span_revalidation_rejects_broken_span(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    source = Path(__file__).resolve().parents[1] / "data" / "knowledge_snapshots" / "snapshots" / INPUT_SNAPSHOTS[0]
    target = tmp_path / "snapshots" / INPUT_SNAPSHOTS[0]
    _copy_tree(source, target)
    criterion_path = target / "criteria" / "crit_src_dosage_and_administration_egfr_<_30_6809_fixture-.json"
    payload = json.loads(criterion_path.read_text())
    payload["sourceProvenance"]["sourceSpanOriginal"] = "this span is not in the label"
    payload["sourceProvenance"]["sourceSpanNormalized"] = "this span is not in the label"
    criterion_path.write_text(json.dumps(payload, indent=2) + "\n")

    _output, report = merge_dailymed_source_snapshots(
        output_snapshot_id=COMBINED_SNAPSHOT_ID,
        input_snapshot_ids=[INPUT_SNAPSHOTS[0]],
        description="span revalidation test",
        snapshot_root=tmp_path,
        mark_active=False,
    )
    assert any(item["reason"] == "source_span_not_substring_of_section" for item in report.rejected)


def test_snapshot_deactivation_removes_governed_findings(merged_snapshot, monkeypatch):
    _output, _report = merged_snapshot
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", COMBINED_SNAPSHOT_ID)
    snapshot_module.active_knowledge_snapshot.cache_clear()
    snapshot = snapshot_module.active_knowledge_snapshot()
    assert snapshot is not None
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 24}},
        medications=[{"generic_name": "metformin", "rxcui": "6809"}],
        snapshot=snapshot,
    )
    assert findings
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    snapshot_module.active_knowledge_snapshot.cache_clear()
    assert snapshot_module.active_knowledge_snapshot() is None
    deactivate_knowledge_snapshot()


def test_domain_isolation_preserves_all_three_domains(merged_snapshot):
    _output, report = merged_snapshot
    assert report.admitted_by_domain["renal"] == 2
    assert report.admitted_by_domain["drug_interaction"] == 1
    assert report.admitted_by_domain["contraindication"] == 1


def test_missing_input_snapshot_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    with pytest.raises(FileNotFoundError):
        merge_dailymed_source_snapshots(
            output_snapshot_id=COMBINED_SNAPSHOT_ID,
            input_snapshot_ids=["snap_missing_input"],
            description="missing input test",
            snapshot_root=tmp_path,
        )


def test_partial_evidence_rejects_criterion(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    source = Path(__file__).resolve().parents[1] / "data" / "knowledge_snapshots" / "snapshots" / INPUT_SNAPSHOTS[2]
    target = tmp_path / "snapshots" / INPUT_SNAPSHOTS[2]
    _copy_tree(source, target)
    criterion_path = next((target / "criteria").glob("*.json"))
    payload = json.loads(criterion_path.read_text())
    payload["evidenceIds"] = ["ev_missing_record"]
    criterion_path.write_text(json.dumps(payload, indent=2) + "\n")

    with pytest.raises(ValueError, match="No criteria admitted"):
        merge_dailymed_source_snapshots(
            output_snapshot_id=COMBINED_SNAPSHOT_ID,
            input_snapshot_ids=[INPUT_SNAPSHOTS[2]],
            description="partial evidence test",
            snapshot_root=tmp_path,
            mark_active=False,
        )


def test_parallel_domain_comparison_against_legacy_slices(merged_snapshot, monkeypatch):
    _output, _report = merged_snapshot
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", COMBINED_SNAPSHOT_ID)
    monkeypatch.setenv("OPENRX_GOVERNED_PARALLEL", "1")
    snapshot_module.active_knowledge_snapshot.cache_clear()
    snapshot = snapshot_module.active_knowledge_snapshot()
    assert snapshot is not None

    renal = evaluate_governed_criteria(
        patient={"labs": {"egfr": 24}},
        medications=[{"generic_name": "metformin", "rxcui": "6809"}],
        snapshot=snapshot,
    )
    ddi = evaluate_governed_criteria(
        patient={},
        medications=[
            {"generic_name": "warfarin", "rxcui": "11289"},
            {"generic_name": "ibuprofen", "rxcui": "5640"},
        ],
        snapshot=snapshot,
    )
    ci = evaluate_governed_criteria(
        patient={"pregnant": True, "age": 28},
        medications=[{"generic_name": "lisinopril", "rxcui": "29046"}],
        snapshot=snapshot,
    )
    assert any(item.category == "renal_contraindication" for item in renal)
    assert any(item.category == "drug_interaction" for item in ddi)
    assert any(item.category == "contraindication" for item in ci)
    monkeypatch.delenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", raising=False)
    monkeypatch.delenv("OPENRX_GOVERNED_PARALLEL", raising=False)
    snapshot_module.active_knowledge_snapshot.cache_clear()


def test_condition_tokens_use_governed_terminology_not_extractor_lists():
    concept = normalize_source_token("pregnancy")
    assert concept is not None
    binding = bind_concept_to_patient_facts(concept["concept_id"])
    assert binding is not None
    assert concept["terminology_version"] == terminology_version()
    assert "pregnancy" in list_terminology_concept_ids()
