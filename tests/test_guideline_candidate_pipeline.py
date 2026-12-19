"""Phase 3.1b — governed guideline criterion candidate pipeline tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.models.guideline_criterion import profile_guideline_criterion
from backend.models.guideline_criterion_candidate import (
    UNPROMOTED_SNAPSHOT_ID,
    GuidelineCriterionCandidate,
    assert_extraction_review_status,
    transition_candidate_review_status,
)
from backend.services.knowledge.guideline_candidate_normalizer import deduplicate_candidates
from backend.services.knowledge.guideline_candidate_pipeline import (
    build_guideline_criterion_candidates,
    write_guideline_criterion_candidates,
)
from backend.services.knowledge.guideline_candidate_validation import (
    mark_candidate_reviewed,
    validate_candidate_artifact,
)
from backend.services.knowledge.ingestion.guideline_extractor import (
    extract_guideline_candidates_from_section,
)
from tests.phase1d_guideline_fixtures import SECTION_KEY, af_corpus_path, governed_source_span

_REPO_ROOT = Path(__file__).resolve().parents[1]
_CAP_CORPUS = _REPO_ROOT / "tests" / "fixtures" / "evidence" / "pulmonary" / "idsa" / "cap_adults_2019"
_AF_GOLDEN_CRITERION = (
    _REPO_ROOT
    / "data"
    / "knowledge_snapshots"
    / "snapshots"
    / "snap_2026_08_guideline_af_v1"
    / "criteria"
    / "crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_acca9055.json"
)
_CANDIDATE_PIPELINE_MODULES = (
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_extractor.py",
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_normalizer.py",
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_validation.py",
    _REPO_ROOT / "backend" / "services" / "knowledge" / "guideline_candidate_pipeline.py",
)
_FAMILY12_MODULES = (
    _REPO_ROOT / "backend" / "services" / "clinical" / "guideline_gaps_production.py",
    _REPO_ROOT / "backend" / "services" / "intelligence" / "families" / "guideline_gaps.py",
    _REPO_ROOT / "backend" / "services" / "intelligence" / "stages" / "guideline_gaps.py",
)


@pytest.fixture
def af_gap_candidate() -> GuidelineCriterionCandidate:
    candidates = build_guideline_criterion_candidates(
        corpus_path=af_corpus_path(),
        section_keys=(SECTION_KEY,),
    )
    gap_candidates = [
        item
        for item in candidates
        if item.proposed_gap_interpretation.get("automaticGapEvaluationEligible")
    ]
    assert len(gap_candidates) == 1
    return gap_candidates[0]


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_valid_recommendation_section_produces_normalized_candidate(af_gap_candidate):
    candidate = af_gap_candidate
    assert candidate.review_status == "candidate"
    assert candidate.guideline_id == "acc_aha_af_2023"
    assert candidate.source_section == SECTION_KEY
    assert candidate.recommended_action.startswith("For patients with atrial fibrillation")
    assert candidate.recommendation_class == "class_i"
    assert candidate.evidence_level == "A"
    assert candidate.proposed_gap_interpretation["derivationKind"] == "recommended_therapy_absent"
    assert candidate.drafted_criterion["knowledgeSnapshotId"] == UNPROMOTED_SNAPSHOT_ID
    assert candidate.validation_results["contractValid"] is True


def test_non_recommendation_text_is_ignored():
    narrative = (
        "Anticoagulation increases the risk of bleeding, so patients with AF are generally "
        "evaluated for bleeding risk as part of shared decision-making about anticoagulation."
    )
    candidates = extract_guideline_candidates_from_section(
        section_key="6_1_2_bleeding_risk_factor_evaluation",
        section_text=narrative,
        section_hierarchy=["6.1.2 Bleeding Risk Factor Evaluation"],
        route_id="atrial_fibrillation",
    )
    assert candidates == []


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_source_provenance_survives_extraction_and_normalization(af_gap_candidate):
    provenance = af_gap_candidate.source_provenance
    assert provenance["sourceDocumentId"] == "guideline:acc_aha_af_2023"
    assert provenance["sourceSection"] == SECTION_KEY
    assert provenance["sourceSpanOriginal"] == governed_source_span()
    assert provenance["sourceQuoteHash"] == af_gap_candidate.source_quote_hash
    assert provenance["recommendationClass"] == "class_i"
    assert provenance["evidenceLevel"] == "A"
    assert af_gap_candidate.document_hash


def test_invalid_candidate_fails_contract_validation():
    broken = GuidelineCriterionCandidate(
        candidate_id="cand_invalid_fixture",
        guideline_id="fixture_guideline",
        guideline_version="2026",
        source_section="broken_section",
        source_pages=[],
        source_excerpt="Broken excerpt.",
        condition=None,
        route_id=None,
        eligibility={"expression": {"kind": "all", "expressions": []}, "conditionKeywords": []},
        exclusions=None,
        recommended_action="",
        recommendation_class=None,
        evidence_level=None,
        proposed_gap_interpretation={},
        extraction_method="fixture",
        extraction_model_version="fixture_extractor",
        extraction_confidence="low",
        review_status="candidate",
        validation_results={},
        source_provenance={},
        source_quote_hash="broken",
        document_hash="broken",
        drafted_criterion={
            "id": "crit_invalid_fixture",
            "knowledgeSnapshotId": UNPROMOTED_SNAPSHOT_ID,
            "subjectCodes": [],
            "criterionType": "guideline_gap",
            "applicability": {"kind": "all", "expressions": []},
            "sourceAction": "",
            "sourceLanguage": "",
            "evidenceIds": [],
            "lifecycleStatus": "extracted",
            "validationMethod": "pending",
            "provenanceClassification": "source_extracted",
        },
    )
    validated = validate_candidate_artifact(broken)
    assert validated.validation_results["contractValid"] is False
    assert "missing_recommended_action" in validated.validation_results["gaps"]


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_candidate_creation_does_not_modify_snapshots(tmp_path, monkeypatch, af_gap_candidate):
    snap_root = tmp_path / "knowledge_snapshots"
    snap_root.mkdir()
    (snap_root / "snapshots").mkdir()
    monkeypatch.setattr("backend.services.knowledge.snapshot._SNAPSHOT_ROOT", snap_root)

    write_guideline_criterion_candidates([af_gap_candidate], output_root=tmp_path / "knowledge_candidates")

    assert list(snap_root.rglob("*.json")) == []


def test_candidate_pipeline_does_not_import_family12_runtime():
    for path in _CANDIDATE_PIPELINE_MODULES:
        source = path.read_text()
        assert "guideline_gaps_production" not in source
        assert "evaluate_guideline_optimizer_rules" not in source
    for path in _FAMILY12_MODULES:
        source = path.read_text()
        assert "guideline_candidate_pipeline" not in source
        assert "build_guideline_criterion_candidates" not in source


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_duplicate_extraction_is_deterministic_and_deduplicated():
    first = build_guideline_criterion_candidates(corpus_path=af_corpus_path())
    second = build_guideline_criterion_candidates(corpus_path=af_corpus_path())
    assert [item.candidate_id for item in first] == [item.candidate_id for item in second]

    duplicated = deduplicate_candidates([*first, *first])
    assert len(duplicated) == len(first)


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_review_status_cannot_become_approved_through_extraction_path(af_gap_candidate):
    assert af_gap_candidate.review_status == "candidate"
    with pytest.raises(ValueError, match="review_status_reserved_for_promotion"):
        transition_candidate_review_status(af_gap_candidate, "approved")
    with pytest.raises(ValueError, match="review_status_reserved_for_promotion"):
        assert_extraction_review_status("approved")

    reviewed = mark_candidate_reviewed(af_gap_candidate)
    assert reviewed.review_status == "reviewed"


@pytest.mark.requires_evidence_corpus("cardiology/acc_aha/af_2023_acc_aha_accp_hrs")
def test_af_candidate_aligns_with_golden_reference_contract(af_gap_candidate):
    golden = json.loads(_AF_GOLDEN_CRITERION.read_text(encoding="utf-8"))
    golden_profile = profile_guideline_criterion(golden)
    candidate_profile = profile_guideline_criterion(af_gap_candidate.drafted_criterion)

    assert candidate_profile.recommended_action.sourceAction == golden_profile.recommended_action.sourceAction
    assert (
        candidate_profile.clinical_eligibility.expression.to_dict()
        == golden_profile.clinical_eligibility.expression.to_dict()
    )
    assert (
        candidate_profile.gap_interpretation.derivationKind
        == golden_profile.gap_interpretation.derivationKind
    )
    assert candidate_profile.source_provenance.guidelineId == golden_profile.source_provenance.guidelineId
    assert (
        candidate_profile.recommended_action.recommendationClass
        == golden_profile.recommended_action.recommendationClass
    )


def test_cap_fixture_extracts_non_af_domain_candidate():
    candidates = build_guideline_criterion_candidates(corpus_path=_CAP_CORPUS)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.guideline_id == "idsa_cap_adults_2019"
    assert candidate.route_id == "community_acquired_pneumonia"
    assert candidate.source_section == "3_1_empiric_antibiotic_therapy_for_outpatients"
    assert "community-acquired pneumonia" in candidate.source_excerpt.lower()
    assert candidate.recommendation_class == "class_i"
    assert candidate.review_status == "candidate"
    assert candidate.drafted_criterion["knowledgeSnapshotId"] == UNPROMOTED_SNAPSHOT_ID
