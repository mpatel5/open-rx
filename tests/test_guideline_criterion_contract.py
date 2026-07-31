"""Phase 3.1a — governed guideline criterion contract and compatibility tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.models.guideline_criterion import (
    is_guideline_criterion,
    profile_guideline_criterion,
    review_status_from_lifecycle,
)
from backend.services.knowledge.guideline_criterion_validation import (
    validate_guideline_criterion_compatibility,
    validate_guideline_criterion_contract,
    validate_structured_criterion_base,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_ROOT = _REPO_ROOT / "tests" / "fixtures" / "guideline_criteria"
_CLINICAL_V1_CRITERIA = (
    _REPO_ROOT
    / "data"
    / "knowledge_snapshots"
    / "snapshots"
    / "snap_2026_07_clinical_v1"
    / "criteria"
)
_AF_SOURCE_CRITERION = (
    _REPO_ROOT
    / "data"
    / "knowledge_snapshots"
    / "snapshots"
    / "snap_2026_08_guideline_af_v1"
    / "criteria"
    / "crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_acca9055.json"
)
AF_SOURCE_CRITERION_ID = (
    "crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_acca9055"
)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text())


@pytest.fixture
def legacy_catalog_criteria() -> list[dict]:
    return [
        _load_json(path)
        for path in sorted(_CLINICAL_V1_CRITERIA.glob("crit_guideline_*.json"))
    ]


@pytest.fixture
def af_source_extracted_criterion() -> dict:
    return _load_json(_AF_SOURCE_CRITERION)


@pytest.mark.parametrize(
    "fixture_name,require_source_provenance",
    [
        ("positive_source_extracted_gap.json", True),
        ("positive_legacy_catalog_gap.json", False),
    ],
)
def test_positive_fixtures_pass_contract(fixture_name: str, require_source_provenance: bool):
    criterion = _load_json(_FIXTURE_ROOT / fixture_name)
    ok, gaps = validate_guideline_criterion_contract(
        criterion,
        require_source_provenance=require_source_provenance,
    )
    assert ok, gaps


@pytest.mark.parametrize(
    "fixture_name,expected_gap",
    [
        ("negative_missing_gap_interpretation.json", "missing_gap_interpretation"),
        ("negative_wrong_criterion_type.json", "invalid_criterion_type"),
    ],
)
def test_negative_fixtures_fail_contract(fixture_name: str, expected_gap: str):
    criterion = _load_json(_FIXTURE_ROOT / fixture_name)
    ok, gaps = validate_guideline_criterion_contract(criterion)
    assert not ok
    assert expected_gap in gaps


def test_profile_separates_eligibility_action_and_gap(af_source_extracted_criterion):
    contract = profile_guideline_criterion(af_source_extracted_criterion)

    assert contract.criterion_id == AF_SOURCE_CRITERION_ID
    assert contract.clinical_eligibility.expression.kind == "any"
    assert contract.clinical_eligibility.conditionKeywords == ["atrial fibrillation"]
    assert "oral anticoagulation" in contract.recommended_action.sourceAction.lower()
    assert contract.gap_interpretation.derivationKind == "recommended_therapy_absent"
    assert contract.gap_interpretation.gapCondition.get("absentQualifyingMedicationConcepts")
    assert contract.source_provenance is not None
    assert contract.source_provenance.guidelineId == "acc_aha_af_2023"
    assert contract.source_provenance.sourceSection == (
        "4_2_1_oral_anticoagulation_for_stroke_prevention"
    )


def test_profile_legacy_catalog_maps_catalog_gap_fields(legacy_catalog_criteria):
    hf_sglt2i = next(
        item for item in legacy_catalog_criteria if item["id"] == "crit_guideline_hf_missing_sglt2i"
    )
    contract = profile_guideline_criterion(hf_sglt2i)

    assert contract.provenance_kind == "legacy_migrated"
    assert contract.review_status == "approved"
    assert contract.gap_interpretation.catalogMatchFields["catalogSourceId"] == "hf_missing_sglt2i"
    assert "sglt2 inhibitor" in contract.gap_interpretation.catalogMatchFields["absentRxclassKeywords"]



def test_all_legacy_catalog_criteria_are_compatible(legacy_catalog_criteria):
    assert len(legacy_catalog_criteria) == 15
    for criterion in legacy_catalog_criteria:
        assert is_guideline_criterion(criterion)
        ok, gaps = validate_guideline_criterion_compatibility(criterion)
        assert ok, f"{criterion['id']}: {gaps}"
        profile_guideline_criterion(criterion)


def test_af_source_extracted_criterion_passes_full_contract(af_source_extracted_criterion):
    ok, gaps = validate_guideline_criterion_contract(
        af_source_extracted_criterion,
        require_source_provenance=True,
    )
    # technically_validated lifecycle is valid for staging; contract allows reviewed status
    assert review_status_from_lifecycle(
        af_source_extracted_criterion["lifecycleStatus"],
        clinical_review_status=af_source_extracted_criterion.get("clinicalReviewStatus"),
    ) == "reviewed"
    assert ok, gaps


def test_legacy_catalog_criteria_pass_lenient_contract(legacy_catalog_criteria):
    for criterion in legacy_catalog_criteria:
        ok, gaps = validate_guideline_criterion_contract(criterion)
        assert ok, f"{criterion['id']}: {gaps}"


def test_structured_criterion_base_parses_all_guideline_snapshots(
    legacy_catalog_criteria,
    af_source_extracted_criterion,
):
    for criterion in [*legacy_catalog_criteria, af_source_extracted_criterion]:
        ok, reason = validate_structured_criterion_base(criterion)
        assert ok, f"{criterion['id']}: {reason}"


def test_review_status_mapping():
    assert review_status_from_lifecycle("extracted") == "candidate"
    assert review_status_from_lifecycle("technically_validated", clinical_review_status="pending") == "reviewed"
    assert review_status_from_lifecycle("active") == "approved"
    assert review_status_from_lifecycle("retired") == "superseded"
