"""Guards for inactive opioid substance candidates and MME pending scaffold."""

from __future__ import annotations

import json
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_V3 = _REPO / "data/knowledge_snapshots/snapshots/snap_2026_08_substance_evidence_v3"


def test_opioid_naloxone_candidate_is_inactive_and_cdc_grounded():
    criterion = json.loads(
        (_V3 / "criteria/crit_production_opioid_naloxone_consider_v3.json").read_text()
    )
    assert criterion["active"] is False
    assert criterion["status"] == "candidate"
    assert criterion["sourceProvenance"]["sourceDocumentId"] == "cdc:guidance:opioid_prescribing"
    assert "naloxone" in criterion["sourceProvenance"]["sourceSpan"].lower()

    evidence = json.loads(
        (_V3 / "evidence/ev_guidance_cdc_naloxone_consider.json").read_text()
    )
    assert evidence["active"] is False
    assert "naloxone" in evidence["exact_source_passage"].lower()


def test_mme_scaffold_is_empty_until_cdc_pdf_intake():
    pending = json.loads(
        (_V3 / "supporting/mme_conversion_factors_pending.json").read_text()
    )
    assert pending["status"] == "pending_source_intake"
    assert pending["conversion_factors"] == []
    assert pending["dose_thresholds"] == []
    assert "manual_import_cdc_opioid_prescribing_guideline_pdf" in pending["blocked_on"]


def test_substance_v3_snapshot_stays_inactive():
    manifest = json.loads((_V3 / "manifest.json").read_text())
    assert manifest["active"] is False
    assert manifest["production_eligible"] is False
    assert manifest["clinical_criteria_count"] >= 2
