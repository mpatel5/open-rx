"""AGS Beers deprescribing criteria promoted into the active production snapshot."""

from __future__ import annotations

import pytest

from backend.services.knowledge.bridge_to_source_promotion import _source_criterion_id
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    active_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)

PRODUCTION_SNAPSHOT_ID = "snap_2026_08_guideline_taps_combined_v1"


@pytest.fixture
def beers_production_snapshot_active(monkeypatch):
    snapshot = activate_knowledge_snapshot(PRODUCTION_SNAPSHOT_ID)
    if snapshot is None:
        pytest.skip("Production TAPS combined snapshot not available.")
    # Env override bypasses the manifest active-flag gate used by the pointer path.
    monkeypatch.setenv("OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT", PRODUCTION_SNAPSHOT_ID)
    active_knowledge_snapshot.cache_clear()
    try:
        yield snapshot
    finally:
        deactivate_knowledge_snapshot()
        active_knowledge_snapshot.cache_clear()


def test_beers_evidence_links_to_geriatrics_care_online(beers_production_snapshot_active):
    from backend.services.knowledge.criterion_evidence import evidence_from_records

    snapshot = active_knowledge_snapshot()
    assert snapshot is not None
    by_id = {record["id"]: record for record in snapshot.evidence}
    for evidence_id in (
        "ev_src_deprescribing_beers_zolpidem_elderly",
        "ev_src_deprescribing_beers_nsaids_elderly_chronic",
        "ev_src_deprescribing_beers_ppi_long_term",
    ):
        record = by_id[evidence_id]
        assert record.get("sourceId") == "ags_beers_2023"
        evidence = evidence_from_records([record])
        assert len(evidence) == 1
        assert evidence[0].reference_url == (
            "https://agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372"
        )


def test_source_criterion_id_strips_deprescribing_prefix():
    assert (
        _source_criterion_id("crit_deprescribing_beers_zolpidem_elderly")
        == "crit_src_beers_zolpidem_elderly"
    )


def test_active_snapshot_includes_promoted_beers_criteria(beers_production_snapshot_active):
    snapshot = active_knowledge_snapshot()
    assert snapshot is not None
    ids = {item["id"] for item in snapshot.criteria}
    assert "crit_src_beers_zolpidem_elderly" in ids
    assert "crit_src_beers_nsaids_elderly_chronic" in ids
    assert "crit_src_beers_ppi_long_term" in ids
    for criterion_id in (
        "crit_src_beers_zolpidem_elderly",
        "crit_src_beers_nsaids_elderly_chronic",
        "crit_src_beers_ppi_long_term",
    ):
        row = next(item for item in snapshot.criteria if item["id"] == criterion_id)
        assert row["knowledgeSnapshotId"] == snapshot.snapshot_id
        assert row["provenanceClassification"] == "source_extracted"
        assert row["criterionType"] == "deprescribing"


def test_mary_78_triggers_beers_zolpidem_nsaid_and_ppi(beers_production_snapshot_active):
    snapshot = active_knowledge_snapshot()
    assert snapshot is not None
    patient = {
        "age": 78,
        "sex": "female",
        "conditions": ["Insomnia", "GERD", "Osteoarthritis", "Atrial fibrillation"],
    }
    medications = [
        {
            "status": "found",
            "generic_name": "zolpidem",
            "raw_name": "Zolpidem",
            "rxcui": "39993",
            "related_concepts": ["Nonbenzodiazepine hypnotic"],
        },
        {
            "status": "found",
            "generic_name": "ibuprofen",
            "raw_name": "Ibuprofen",
            "rxcui": "5640",
            "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
        },
        {
            "status": "found",
            "generic_name": "omeprazole",
            "raw_name": "Omeprazole",
            "rxcui": "7646",
            "related_concepts": ["Proton Pump Inhibitor"],
        },
    ]
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
    )
    ids = {
        (finding.extra or {}).get("structured_criterion_id")
        for finding in findings
    }
    assert "crit_src_beers_zolpidem_elderly" in ids
    assert "crit_src_beers_nsaids_elderly_chronic" in ids
    assert "crit_src_beers_ppi_long_term" in ids


def test_ci_deprescribing_stage_surfaces_governed_beers(beers_production_snapshot_active):
    from backend.services.intelligence.families.deprescribing import (
        evaluate_deprescribing_findings,
    )

    patient = {
        "age": 78,
        "sex": "female",
        "conditions": ["Insomnia", "GERD", "Osteoarthritis"],
    }
    medications = [
        {
            "status": "found",
            "generic_name": "zolpidem",
            "raw_name": "Zolpidem",
            "rxcui": "39993",
            "related_concepts": ["Nonbenzodiazepine hypnotic"],
        },
        {
            "status": "found",
            "generic_name": "ibuprofen",
            "raw_name": "Ibuprofen",
            "rxcui": "5640",
            "related_concepts": ["Nonsteroidal Anti-inflammatory Drug"],
        },
        {
            "status": "found",
            "generic_name": "omeprazole",
            "raw_name": "Omeprazole",
            "rxcui": "7646",
            "related_concepts": ["Proton Pump Inhibitors"],
        },
    ]
    findings, report = evaluate_deprescribing_findings(
        patient=patient,
        medications=medications,
    )
    ids = {
        (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
        for finding in findings
    }
    assert "crit_src_beers_zolpidem_elderly" in ids
    assert "crit_src_beers_nsaids_elderly_chronic" in ids
    assert "crit_src_beers_ppi_long_term" in ids
    assert report["deprescribing_finding_count"] >= 3
    report_ids = {entry.get("structured_criterion_id") or entry.get("rule_id") for entry in report["findings"]}
    assert "crit_src_beers_zolpidem_elderly" in report_ids
