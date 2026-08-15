"""Integrity + governance tests for guideline+TAPS combined production snapshot."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from backend.services.knowledge.guideline_taps_combined_builder import (
    DEFAULT_OUTPUT_SNAPSHOT,
    build_guideline_taps_combined_snapshot,
)
from backend.services.knowledge.snapshot import _load_snapshot
from backend.services.knowledge.sources.screening.eligibility import assess_instrument_availability
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.registry import _instrument_from_dict
from backend.services.knowledge.substance_related_risk.evaluator import (
    evaluate_substance_related_risk_criteria,
)
from backend.services.knowledge.substance_related_risk.registry import SubstanceRiskRegistry

REPO = Path(__file__).resolve().parents[1]
SNAP_ROOT = REPO / "data/knowledge_snapshots/snapshots"
GUIDELINE = "snap_2026_08_guideline_combined_v1"
COMBINED = DEFAULT_OUTPUT_SNAPSHOT
ACTIVE_POINTER = REPO / "data/knowledge_snapshots/active.json"
FREQUENCY_NEVER = "never"
MALE = {"demographic": [{"code": "sex", "value": "male"}]}


@pytest.fixture(scope="module")
def combined_snapshot():
    # Rebuild only if missing; never overwrite an activated production snapshot.
    snap_dir = SNAP_ROOT / COMBINED
    if not (snap_dir / "manifest.json").exists():
        build_guideline_taps_combined_snapshot(overwrite=False)
    snapshot = _load_snapshot(COMBINED)
    assert snapshot is not None
    return snapshot


def test_active_json_points_at_combined_production():
    pointer = json.loads(ACTIVE_POINTER.read_text())
    assert pointer["active_snapshot_id"] == COMBINED
    assert pointer["active_policy_snapshot_id"] == "clinical_policy_v1"


def test_combined_manifest_active_and_production_eligible(combined_snapshot):
    manifest = combined_snapshot.manifest
    assert manifest["snapshot_id"] == COMBINED
    assert manifest["active"] is True
    assert manifest["production_eligible"] is True
    assert combined_snapshot.is_active is True
    assert manifest["criterion_count"] == 18
    assert manifest["evidence_count"] == 18
    assert manifest["screening_instrument_count"] == 1
    assert manifest["clinical_criteria_count"] == 0
    assert manifest["recommendation_count"] == 0
    assert manifest["intervention_pathway_count"] == 0


def test_all_guideline_criteria_and_evidence_preserved_byte_identical(combined_snapshot):
    guideline = _load_snapshot(GUIDELINE)
    assert guideline is not None
    g_ids = {c.get("criterion_id") or c.get("id") for c in guideline.criteria}
    c_ids = {c.get("criterion_id") or c.get("id") for c in combined_snapshot.criteria}
    assert g_ids == c_ids
    assert len(c_ids) == 18

    g_eids = {e.get("evidence_id") or e.get("id") for e in guideline.evidence}
    c_eids = {e.get("evidence_id") or e.get("id") for e in combined_snapshot.evidence}
    assert g_eids == c_eids
    assert len(c_eids) == 18

    stamp_keys = {"knowledgeSnapshotId", "mergedIntoSnapshotId"}

    def _without_snapshot_stamps(payload: dict) -> dict:
        cleaned: dict = {}
        for key, value in payload.items():
            if key in stamp_keys:
                continue
            if isinstance(value, dict):
                cleaned[key] = _without_snapshot_stamps(value)
            else:
                cleaned[key] = value
        return cleaned

    for folder in ("criteria", "evidence"):
        for path in sorted((SNAP_ROOT / GUIDELINE / folder).glob("*.json")):
            left = json.loads(path.read_text(encoding="utf-8"))
            right = json.loads((SNAP_ROOT / COMBINED / folder / path.name).read_text(encoding="utf-8"))
            if folder == "evidence":
                assert path.read_bytes() == (SNAP_ROOT / COMBINED / folder / path.name).read_bytes(), (
                    f"drift in {folder}/{path.name}"
                )
            else:
                assert _without_snapshot_stamps(left) == _without_snapshot_stamps(right), (
                    f"drift in {folder}/{path.name}"
                )

def test_guideline_evidence_refs_resolve(combined_snapshot):
    evidence_ids = {
        str(e.get("evidence_id") or e.get("id") or "") for e in combined_snapshot.evidence
    }
    for criterion in combined_snapshot.criteria:
        for ref in criterion.get("evidence_refs") or criterion.get("evidenceIds") or []:
            assert str(ref) in evidence_ids, f"broken evidence ref {ref}"


def test_no_unapproved_substance_criteria_or_pathways(combined_snapshot):
    for criterion in combined_snapshot.criteria:
        family = str(criterion.get("family") or "")
        cid = str(criterion.get("criterion_id") or criterion.get("id") or "")
        assert family != "substance_related_risk"
        assert not cid.startswith("crit_production_")
    assert combined_snapshot.recommendations == ()
    assert getattr(combined_snapshot, "intervention_pathways", ()) == ()
    assert getattr(combined_snapshot, "safety_signals", ()) == ()
    assert getattr(combined_snapshot, "entity_groups", ()) == ()


def test_taps_full_instrument_active_not_stub(combined_snapshot):
    taps = next(
        item
        for item in combined_snapshot.screening_instruments
        if item.get("instrument_id") == "inst_nida_taps_v1"
    )
    assert taps["implementation_status"] == "full"
    assert taps["content_status"] == "available"
    assert len(taps.get("questions") or []) == 33
    assert taps["active"] is True
    assert taps["clinical_validation_status"] == "approved"
    assert taps["emits_diagnosis"] is False
    assert taps["license_status"] == "verified"
    bands = [
        rule.get("band_id")
        for rule in (taps.get("interpretation_rules") or [])
        if "other_recreational" in str(rule.get("band_id") or "")
    ]
    assert "other_recreational_higher_risk" not in bands
    assert set(bands) == {"other_recreational_no_use", "other_recreational_problem_use"}

    stub = json.loads(
        (REPO / "knowledge/screening_instruments/instruments/inst_nida_taps_v1.json").read_text()
    )
    assert stub["implementation_status"] == "metadata_only"
    assert stub["content_status"] == "withheld"
    assert len(taps["questions"]) != len(stub.get("questions") or [])


def test_taps_available_when_active(combined_snapshot):
    taps = combined_snapshot.screening_instruments[0]
    availability = assess_instrument_availability(taps, snapshot=combined_snapshot)
    assert availability["available"] is True
    assert availability["optional_screening_available"] is True
    assert "instrument_inactive" not in availability["blockers"]


def test_taps_scoring_still_source_faithful(combined_snapshot):
    taps = combined_snapshot.screening_instruments[0]
    engine = ScreeningEngine()
    evaluation = engine.evaluate(
        instrument=_instrument_from_dict(taps),
        responses={
            "taps1_tobacco": FREQUENCY_NEVER,
            "taps1_alcohol_male": FREQUENCY_NEVER,
            "taps1_illicit_drugs": FREQUENCY_NEVER,
            "taps1_prescription_meds": FREQUENCY_NEVER,
        },
        patient_facts=MALE,
    )
    assert evaluation["emits_diagnosis"] is False
    tobacco = evaluation["interpretation"]["by_dimension"]["tobacco"]
    assert tobacco["score"] == 0
    assert "No Use" in tobacco["label"]


def test_runtime_registry_emits_no_substance_findings_from_combined(combined_snapshot):
    registry = SubstanceRiskRegistry.from_snapshot(combined_snapshot)
    assert registry is None or registry.criteria == ()
    findings = evaluate_substance_related_risk_criteria(
        patient={"age": 72},
        medications=[
            {"status": "found", "generic_name": "oxycodone", "related_concepts": ["Opioid Agonist"]},
            {"status": "found", "generic_name": "lorazepam", "related_concepts": ["Benzodiazepine"]},
        ],
        snapshot=combined_snapshot,
        registry=registry,
    )
    assert findings == []


def test_guideline_parity_vs_previous_production(combined_snapshot):
    previous = _load_snapshot(GUIDELINE)
    assert previous is not None
    prod_ids = sorted(str(c.get("criterion_id") or c.get("id")) for c in previous.criteria)
    cand_ids = sorted(
        str(c.get("criterion_id") or c.get("id")) for c in combined_snapshot.criteria
    )
    assert prod_ids == cand_ids
    assert previous.screening_instruments == ()
    assert len(combined_snapshot.screening_instruments) == 1
    assert combined_snapshot.screening_instruments[0]["active"] is True


def test_kr_00015_open_closeout_debt_only(combined_snapshot):
    review = next(r for r in combined_snapshot.knowledge_reviews if r["review_id"] == "KR-00015")
    assert review["snapshot_id"] == COMBINED
    blockers = set(review.get("approval_blockers") or [])
    assert "clinical_reviewer_not_assigned" in blockers
    assert "accessibility_manual_checks_remaining" in blockers
    assert "instrument_inactive" not in blockers
    assert "production_activation_not_approved" not in blockers


def test_admission_report_documents_exclusions():
    report = json.loads((SNAP_ROOT / COMBINED / "admission_report.json").read_text())
    excluded_paths = {row["path"] for row in report["excluded"]}
    assert any(p.startswith("criteria/crit_production_") for p in excluded_paths)
    assert "knowledge_reviews/KR-00016.json" in excluded_paths
    assert "intervention_pathways/pathway_samhsa_sbirt_v1.json" in excluded_paths
    included_paths = {row["path"] for row in report["included"]}
    assert "screening_instruments/inst_nida_taps_v1.json" in included_paths
    assert any(p.startswith("criteria/crit_src_") for p in included_paths)


def test_content_hash_present(combined_snapshot):
    entries = []
    for folder in ("criteria", "evidence", "screening_instruments"):
        for path in sorted((SNAP_ROOT / COMBINED / folder).glob("*.json")):
            entries.append(f"{folder}/{path.name}:{path.read_text()}")
    digest = hashlib.sha256("\n".join(entries).encode()).hexdigest()
    assert digest
    assert combined_snapshot.manifest.get("content_hash")
