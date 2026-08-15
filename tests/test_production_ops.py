"""Tests for production operations (Phase 3.6)."""

from __future__ import annotations

import json

import pytest

from backend.services.knowledge.production_ops import (
    apply_production_defaults,
    bootstrap_production_operations,
    build_production_health_report,
    governed_guideline_catalog_runtime_disabled,
    production_defaults_disabled,
)
from backend.services.knowledge.guideline_gaps_governed_runtime import (
    GOVERNED_RUNTIME_MASTER_ENV,
    catalog_skip_rule_ids_for_runtime,
)


@pytest.fixture(autouse=True)
def _disable_production_defaults(monkeypatch):
    monkeypatch.setenv("OPENRX_DISABLE_PRODUCTION_DEFAULTS", "1")
    monkeypatch.delenv(GOVERNED_RUNTIME_MASTER_ENV, raising=False)


def test_apply_production_defaults_sets_flags(monkeypatch):
    monkeypatch.delenv("OPENRX_DISABLE_PRODUCTION_DEFAULTS", raising=False)
    for name in (
        "OPENRX_GUIDELINE_GAPS_GOVERNED_RUNTIME",
        "OPENRX_GUIDELINE_GAPS_GOVERNED_AF",
        "OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA",
        "OPENRX_REQUIRE_GOVERNED_KNOWLEDGE",
        "OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY",
    ):
        monkeypatch.delenv(name, raising=False)
    applied = apply_production_defaults()
    assert GOVERNED_RUNTIME_MASTER_ENV in applied
    assert applied.get("OPENRX_REQUIRE_GOVERNED_KNOWLEDGE") == "1"
    assert applied.get("OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY") == "1"
    assert governed_guideline_catalog_runtime_disabled() is True


def test_production_defaults_disabled(monkeypatch):
    monkeypatch.setenv("OPENRX_DISABLE_PRODUCTION_DEFAULTS", "1")
    assert production_defaults_disabled() is True
    assert apply_production_defaults() == {}


def test_build_combined_guideline_snapshot(tmp_path):
    from backend.services.knowledge.combined_snapshot_builder import merge_dailymed_source_snapshots
    import shutil
    from pathlib import Path

    snapshot_root = tmp_path / "knowledge_snapshots"
    repo_root = Path(__file__).resolve().parents[1]
    for snap_id in (
        "snap_2026_08_guideline_af_v1",
        "snap_2026_08_guideline_lipids_v1",
    ):
        src = repo_root / "data/knowledge_snapshots/snapshots" / snap_id
        shutil.copytree(src, snapshot_root / "snapshots" / snap_id)

    path, report = merge_dailymed_source_snapshots(
        output_snapshot_id="snap_test_guideline_combined_v1",
        input_snapshot_ids=[
            "snap_2026_08_guideline_af_v1",
            "snap_2026_08_guideline_lipids_v1",
        ],
        description="test combined guideline snapshot",
        snapshot_root=snapshot_root,
    )
    assert report.admitted
    assert (path / "manifest.json").exists()


def test_health_report_flags_missing_snapshot(monkeypatch):
    monkeypatch.setenv(GOVERNED_RUNTIME_MASTER_ENV, "1")
    report = build_production_health_report()
    assert report["governed_catalog_suppressed"] is True
    assert report["healthy"] is False or report["loaded_snapshot_id"] is not None


def test_catalog_skip_when_governed_enabled_without_snapshot(monkeypatch):
    monkeypatch.setenv(GOVERNED_RUNTIME_MASTER_ENV, "1")
    skip = catalog_skip_rule_ids_for_runtime(snapshot=None)
    assert "hf_missing_sglt2i" in skip


def test_bootstrap_production_operations_healthy(monkeypatch, tmp_path):
    import shutil
    from pathlib import Path

    monkeypatch.delenv("OPENRX_DISABLE_PRODUCTION_DEFAULTS", raising=False)
    snapshot_root = tmp_path / "knowledge_snapshots"
    repo_root = Path(__file__).resolve().parents[1]
    for snap_id in (
        "snap_2026_08_guideline_af_v1",
        "snap_2026_08_guideline_af_bleeding_v1",
        "snap_2026_08_guideline_hyperkalemia_v1",
        "snap_2026_08_guideline_heart_failure_v1",
        "snap_2026_08_guideline_ckd_diabetes_v1",
        "snap_2026_08_guideline_diabetes_v1",
        "snap_2026_08_guideline_copd_v1",
        "snap_2026_08_guideline_asthma_v1",
        "snap_2026_08_guideline_hypertension_v1",
        "snap_2026_08_guideline_lipids_v1",
        "snap_2026_08_deprescribing_beers_v1",
    ):
        src = repo_root / "data/knowledge_snapshots/snapshots" / snap_id
        shutil.copytree(src, snapshot_root / "snapshots" / snap_id)

    monkeypatch.setattr(
        "backend.services.knowledge.production_ops._SNAPSHOT_ROOT",
        snapshot_root,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        snapshot_root,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.guideline_candidate_promotion._SNAPSHOT_ROOT",
        snapshot_root,
    )
    active_pointer = snapshot_root / "active.json"
    monkeypatch.setattr("backend.services.knowledge.snapshot._ACTIVE_POINTER", active_pointer)
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._read_active_pointer",
        lambda: json.loads(active_pointer.read_text(encoding="utf-8"))
        if active_pointer.exists()
        else {"active_snapshot_id": None, "active_policy_snapshot_id": "clinical_policy_v1"},
    )
    result = bootstrap_production_operations(activate_snapshot=True)
    assert result["snapshot"]["criterion_count"] == 18
    assert result["snapshot"]["snapshot_id"] == "snap_2026_08_guideline_combined_v1"
    assert result["health"]["loaded_snapshot_id"] is not None
    assert result["health"]["governed_catalog_suppressed"] is True
    assert result["health"]["missing_governed_criteria"] == []


def test_bootstrap_prefers_taps_combined_when_present(monkeypatch, tmp_path):
    import shutil
    from pathlib import Path

    from backend.services.knowledge.production_ops import (
        PRODUCTION_ACTIVE_SNAPSHOT_ID,
        PRODUCTION_GUIDELINE_COMBINED_SNAPSHOT_ID,
    )

    monkeypatch.delenv("OPENRX_DISABLE_PRODUCTION_DEFAULTS", raising=False)
    snapshot_root = tmp_path / "knowledge_snapshots"
    repo_root = Path(__file__).resolve().parents[1]
    for snap_id in (
        PRODUCTION_GUIDELINE_COMBINED_SNAPSHOT_ID,
        PRODUCTION_ACTIVE_SNAPSHOT_ID,
    ):
        src = repo_root / "data/knowledge_snapshots/snapshots" / snap_id
        shutil.copytree(src, snapshot_root / "snapshots" / snap_id)

    monkeypatch.setattr(
        "backend.services.knowledge.production_ops._SNAPSHOT_ROOT",
        snapshot_root,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        snapshot_root,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.guideline_candidate_promotion._SNAPSHOT_ROOT",
        snapshot_root,
    )
    active_pointer = snapshot_root / "active.json"
    active_pointer.write_text(
        json.dumps(
            {
                "active_snapshot_id": PRODUCTION_GUIDELINE_COMBINED_SNAPSHOT_ID,
                "active_policy_snapshot_id": "clinical_policy_v1",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("backend.services.knowledge.snapshot._ACTIVE_POINTER", active_pointer)
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._read_active_pointer",
        lambda: json.loads(active_pointer.read_text(encoding="utf-8")),
    )

    result = bootstrap_production_operations(activate_snapshot=True)
    assert result["snapshot"]["snapshot_id"] == PRODUCTION_ACTIVE_SNAPSHOT_ID
    assert result["snapshot"]["activated"] is True
    assert json.loads(active_pointer.read_text(encoding="utf-8"))["active_snapshot_id"] == (
        PRODUCTION_ACTIVE_SNAPSHOT_ID
    )


def test_guideline_gaps_production_skips_catalog_when_master_enabled(monkeypatch, tmp_path):
    import shutil
    from pathlib import Path

    from backend.services.clinical.guideline_gaps_production import build_guideline_gaps_production

    monkeypatch.delenv("OPENRX_DISABLE_PRODUCTION_DEFAULTS", raising=False)
    monkeypatch.setenv(GOVERNED_RUNTIME_MASTER_ENV, "1")
    snapshot_root = tmp_path / "knowledge_snapshots"
    repo_root = Path(__file__).resolve().parents[1]
    combined = repo_root / "data/knowledge_snapshots/snapshots/snap_2026_08_guideline_combined_v1"
    dest = snapshot_root / "snapshots/snap_2026_08_guideline_combined_v1"
    shutil.copytree(combined, dest)
    # Production pointer now prefers taps-combined; guideline-only bundle stays
    # inactive on disk. Mark the isolated copy active so the loader accepts it.
    manifest_path = dest / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["active"] = True
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    monkeypatch.setattr("backend.services.knowledge.snapshot._SNAPSHOT_ROOT", snapshot_root)
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._read_active_pointer",
        lambda: {
            "active_snapshot_id": "snap_2026_08_guideline_combined_v1",
            "active_policy_snapshot_id": "clinical_policy_v1",
        },
    )
    from backend.services.knowledge.snapshot import active_knowledge_snapshot

    active_knowledge_snapshot.cache_clear()

    result = build_guideline_gaps_production(
        medications=[{
            "status": "found",
            "generic_name": "dapagliflozin",
            "raw_name": "Farxiga 10 mg",
            "related": {"IN": ["dapagliflozin"]},
        }],
        patient={
            "age": 68,
            "conditions": ["heart failure"],
            "labs": {"egfr": 55},
        },
    )
    assert result.governed_runtime.get("enabled") is True
    assert all(
        finding.get("match_type") != "guideline_optimizer_rule"
        for finding in result.findings
    )


def test_guideline_rag_evidence_resolves_reference_url_from_source_registry():
    from backend.services.knowledge.criterion_evidence import evidence_from_records

    evidence = evidence_from_records([
        {
            "sourceType": "guideline_rag",
            "sourceId": "acc_aha_af_2023",
            "sourceTitle": "ACC/AHA 2023 Atrial Fibrillation",
            "excerpt": "NSAIDs increase bleeding risk with anticoagulation.",
        }
    ])
    assert len(evidence) == 1
    assert evidence[0].reference_url.startswith("http")


@pytest.mark.live
def test_polypharmacy_demo_passes_evidence_validation_with_production_defaults(monkeypatch):
    from backend.api import _run_analysis
    from backend.services.knowledge.production_ops import bootstrap_production_operations
    from backend.services.reports.evidence_metadata import validate_findings_catalog

    costplus_stub = lambda *args, **kwargs: {
        "refreshed": False,
        "product_count": 0,
        "latest_updated_at": None,
        "ttl_seconds": 86400,
        "db_path": "openrx_costplus.db",
        "source": "Cost Plus Drugs Local Database",
    }
    monkeypatch.setattr(
        "backend.pipeline.orchestrator.ensure_costplus_products",
        costplus_stub,
    )
    monkeypatch.setattr(
        "backend.services.optimization.cost.ensure_costplus_products",
        costplus_stub,
    )
    bootstrap_production_operations()
    result = _run_analysis(file_path="examples/demo_inputs/test_polypharmacy.txt")
    catalog = result["result"].get("findings_catalog") or {}
    validate_findings_catalog(catalog)
    assert result["ok"] is True
