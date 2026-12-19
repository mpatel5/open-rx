"""Phase 3.1c-1 — governed guideline candidate promotion gate tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.models.guideline_criterion_candidate import GuidelineCriterionCandidate
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.guideline_candidate_pipeline import build_guideline_criterion_candidates
from backend.services.knowledge.guideline_candidate_promotion import (
    activate_promoted_guideline_snapshot,
    approve_reviewed_candidate,
    promote_reviewed_candidates_to_snapshot,
    rollback_guideline_snapshot_activation,
)
from backend.services.knowledge.guideline_candidate_promotion_validation import (
    validate_promotion_readiness,
)
from backend.services.knowledge.guideline_candidate_validation import mark_candidate_reviewed
from backend.services.knowledge.provenance_policy import is_production_eligible_criterion
from backend.services.knowledge.snapshot import active_knowledge_snapshot
from tests.phase1d_guideline_fixtures import SECTION_KEY, af_corpus_path, af_patient

_REPO_ROOT = Path(__file__).resolve().parents[1]
_EXTRACTION_MODULES = (
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_pipeline.py",
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_extractor.py",
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_normalizer.py",
)
_PROMOTION_MODULES = (
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_promotion.py",
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_promotion_validation.py",
)


@pytest.fixture
def promotion_roots(tmp_path, monkeypatch):
    snap_root = tmp_path / "knowledge_snapshots"
    (snap_root / "snapshots").mkdir(parents=True)
    (snap_root / "policy_snapshots").mkdir(parents=True)
    (snap_root / "active.json").write_text(
        json.dumps({"active_snapshot_id": None, "active_policy_snapshot_id": "clinical_policy_v1"}),
        encoding="utf-8",
    )
    policy = {
        "policy_snapshot_id": "clinical_policy_v1",
        "severity_policy_version": "source_strength_v1",
        "severity_mapping": {"default_severity": "medium", "patterns": [], "legacy_severity_map": {}},
        "source_conflict_policy": {"resolution": "surface_conflict"},
    }
    (snap_root / "policy_snapshots" / "clinical_policy_v1.json").write_text(
        json.dumps(policy),
        encoding="utf-8",
    )
    candidate_root = tmp_path / "knowledge_candidates"
    monkeypatch.setattr("backend.services.knowledge.snapshot._SNAPSHOT_ROOT", snap_root)
    monkeypatch.setattr("backend.services.knowledge.snapshot._ACTIVE_POINTER", snap_root / "active.json")
    monkeypatch.setattr("backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT", snap_root)
    monkeypatch.setattr("backend.services.knowledge.combined_snapshot_builder._SNAPSHOT_ROOT", snap_root)
    monkeypatch.setattr("backend.services.knowledge.guideline_candidate_promotion._SNAPSHOT_ROOT", snap_root)
    monkeypatch.setattr("backend.services.knowledge.guideline_candidate_promotion._CANDIDATE_ROOT", candidate_root)
    monkeypatch.setattr(
        "backend.services.knowledge.clinical_review._SNAPSHOT_ROOT",
        snap_root,
    )
    return {"snapshot_root": snap_root, "candidate_root": candidate_root}


@pytest.fixture
def reviewed_af_gap_candidate() -> GuidelineCriterionCandidate:
    candidates = build_guideline_criterion_candidates(
        corpus_path=af_corpus_path(),
        section_keys=(SECTION_KEY,),
    )
    gap = next(
        item
        for item in candidates
        if item.proposed_gap_interpretation.get("automaticGapEvaluationEligible")
    )
    reviewed = mark_candidate_reviewed(gap)
    ready, gaps = validate_promotion_readiness(reviewed)
    assert ready, gaps
    return reviewed


@pytest.fixture
def reviewed_rate_control_candidate() -> GuidelineCriterionCandidate:
    candidates = build_guideline_criterion_candidates(corpus_path=af_corpus_path())
    rate_control = next(
        item
        for item in candidates
        if item.source_section == "4_2_2_rate_control"
    )
    return mark_candidate_reviewed(rate_control)


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_reviewed_candidate_promotes_to_approved_snapshot(
    promotion_roots,
    reviewed_af_gap_candidate,
):
    result = promote_reviewed_candidates_to_snapshot(
        [reviewed_af_gap_candidate],
        snapshot_id="snap_test_af_promoted_v1",
        description="AF oral anticoagulation promoted from reviewed candidate",
        reviewer_identity="pharmacist.reviewer@openrx.test",
        snapshot_root=promotion_roots["snapshot_root"],
        candidate_root=promotion_roots["candidate_root"],
    )
    criterion = result.approved_criteria[0]
    assert criterion["lifecycleStatus"] == "active"
    assert is_production_eligible_criterion(criterion)
    assert criterion["promotionRecord"]["promotedFromCandidateId"] == reviewed_af_gap_candidate.candidate_id
    assert active_knowledge_snapshot() is None

    manifest = json.loads((result.snapshot_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["active"] is False
    assert manifest["activation_required"] is True
    assert manifest["promoted_from_candidate_ids"] == [reviewed_af_gap_candidate.candidate_id]


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_non_reviewed_candidate_rejected_for_promotion(reviewed_af_gap_candidate):
    candidate = reviewed_af_gap_candidate
    payload = candidate.to_dict()
    payload["review_status"] = "candidate"
    not_reviewed = GuidelineCriterionCandidate.from_dict(payload)
    ready, gaps = validate_promotion_readiness(not_reviewed)
    assert not ready
    assert "review_status_not_reviewed:candidate" in gaps


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_ambiguous_eligibility_rejected_for_promotion(reviewed_rate_control_candidate):
    ready, gaps = validate_promotion_readiness(reviewed_rate_control_candidate)
    assert not ready
    assert "ambiguous_diagnosis_binding" in gaps or "comparison_missing_code" in gaps


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_promotion_requires_complete_source_provenance(reviewed_af_gap_candidate):
    broken = GuidelineCriterionCandidate.from_dict(reviewed_af_gap_candidate.to_dict())
    drafted = dict(broken.drafted_criterion)
    provenance = dict(drafted.get("sourceProvenance") or {})
    provenance.pop("documentHash", None)
    drafted["sourceProvenance"] = provenance
    broken.drafted_criterion = drafted
    ready, gaps = validate_promotion_readiness(broken)
    assert not ready
    assert "incomplete_source_provenance" in gaps


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_promotion_generates_new_snapshot_and_preserves_lineage(
    promotion_roots,
    reviewed_af_gap_candidate,
):
    result = promote_reviewed_candidates_to_snapshot(
        [reviewed_af_gap_candidate],
        snapshot_id="snap_test_af_promoted_v2",
        description="Lineage test snapshot",
        reviewer_identity="pharmacist.reviewer@openrx.test",
        promotion_id="promo_test_af_v1",
        snapshot_root=promotion_roots["snapshot_root"],
        candidate_root=promotion_roots["candidate_root"],
    )
    record = result.promotion_record
    assert record.promotion_id == "promo_test_af_v1"
    assert record.candidate_ids == [reviewed_af_gap_candidate.candidate_id]
    assert reviewed_af_gap_candidate.source_quote_hash in record.source_quote_hashes

    promotion_path = (
        promotion_roots["candidate_root"]
        / reviewed_af_gap_candidate.guideline_id
        / "promotions"
        / "promo_test_af_v1.json"
    )
    assert promotion_path.exists()


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_duplicate_snapshot_id_rejected(promotion_roots, reviewed_af_gap_candidate):
    promote_reviewed_candidates_to_snapshot(
        [reviewed_af_gap_candidate],
        snapshot_id="snap_test_af_promoted_dup",
        description="First promotion",
        reviewer_identity="pharmacist.reviewer@openrx.test",
        snapshot_root=promotion_roots["snapshot_root"],
        candidate_root=promotion_roots["candidate_root"],
    )
    with pytest.raises(ValueError, match="snapshot_already_exists"):
        promote_reviewed_candidates_to_snapshot(
            [reviewed_af_gap_candidate],
            snapshot_id="snap_test_af_promoted_dup",
            description="Duplicate promotion",
            reviewer_identity="pharmacist.reviewer@openrx.test",
            snapshot_root=promotion_roots["snapshot_root"],
            candidate_root=promotion_roots["candidate_root"],
        )


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_explicit_activation_and_rollback(
    promotion_roots,
    reviewed_af_gap_candidate,
    monkeypatch,
):
    from backend.services.knowledge.policy_loader import clear_policy_cache

    monkeypatch.setattr(
        "backend.services.knowledge.policy_loader._POLICY_ROOT",
        promotion_roots["snapshot_root"] / "policy_snapshots",
    )
    monkeypatch.setattr(
        "backend.services.knowledge.policy_loader._ACTIVE_POINTER",
        promotion_roots["snapshot_root"] / "active.json",
    )
    clear_policy_cache()

    promote_reviewed_candidates_to_snapshot(
        [reviewed_af_gap_candidate],
        snapshot_id="snap_test_af_promoted_activate",
        description="Activation test snapshot",
        reviewer_identity="pharmacist.reviewer@openrx.test",
        snapshot_root=promotion_roots["snapshot_root"],
        candidate_root=promotion_roots["candidate_root"],
    )
    assert active_knowledge_snapshot() is None

    activated = activate_promoted_guideline_snapshot(
        "snap_test_af_promoted_activate",
        snapshot_root=promotion_roots["snapshot_root"],
    )
    assert activated is not None
    assert activated.snapshot_id == "snap_test_af_promoted_activate"

    patient, risk_calculators = af_patient(sex="male", score=3)
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=[],
        snapshot=activated,
        risk_calculators=risk_calculators,
    )
    assert findings

    rollback_guideline_snapshot_activation()
    assert active_knowledge_snapshot() is None
    assert evaluate_governed_criteria(
        patient=patient,
        medications=[],
        risk_calculators=risk_calculators,
    ) == []


def test_extraction_pipeline_does_not_reference_promotion_gate():
    for path in _EXTRACTION_MODULES:
        source = path.read_text()
        assert "guideline_candidate_promotion" not in source
        assert "activate_promoted_guideline_snapshot" not in source
        assert "promote_reviewed_candidates_to_snapshot" not in source


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_promotion_gate_does_not_auto_activate(reviewed_af_gap_candidate, promotion_roots):
    source = (_REPO_ROOT / "backend/services/knowledge/guideline_candidate_promotion.py").read_text()
    promote_block = source.split("def activate_promoted_guideline_snapshot", 1)[0]
    assert "activate_knowledge_snapshot(" not in promote_block

    promote_reviewed_candidates_to_snapshot(
        [reviewed_af_gap_candidate],
        snapshot_id="snap_test_af_promoted_no_auto_activate",
        description="No auto activation",
        reviewer_identity="pharmacist.reviewer@openrx.test",
        snapshot_root=promotion_roots["snapshot_root"],
        candidate_root=promotion_roots["candidate_root"],
    )
    assert active_knowledge_snapshot() is None


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_approve_reviewed_candidate_records_reviewer_metadata(reviewed_af_gap_candidate):
    criterion = approve_reviewed_candidate(
        reviewed_af_gap_candidate,
        snapshot_id="snap_test_metadata",
        promotion_id="promo_test_metadata",
        reviewer_identity="pharmacist.reviewer@openrx.test",
    )
    assert criterion["promotionRecord"]["reviewerIdentity"] == "pharmacist.reviewer@openrx.test"
    assert criterion["promotionRecord"]["promotedFromCandidateId"] == reviewed_af_gap_candidate.candidate_id
    assert criterion["sourceProvenance"]["promotedFromCandidateId"] == reviewed_af_gap_candidate.candidate_id
