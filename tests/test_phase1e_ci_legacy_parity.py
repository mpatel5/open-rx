"""Phase 1E — source fidelity vs legacy parity for contraindication extraction."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from backend.models.finding import Finding
from backend.services.findings.adapters import adapt_contraindication_report
from backend.services.knowledge.dailymed_ci_snapshot_pipeline import build_dailymed_ci_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.safety.contraindications import check_contraindications
from tests.phase1e_ci_fixtures import (
    CONTRAINDICATIONS_TEXT,
    SNAPSHOT_ID,
    ace_inhibitor_subject_codes,
    fixture_document_fetcher,
    fixture_search_result,
    pregnancy_applicability,
    pregnancy_condition_tokens,
)


def _lisinopril_med():
    return {
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 20 mg",
        "rxcui": "29046",
        "related": {"IN": ["lisinopril"]},
        "related_concepts": ["ACE Inhibitor"],
    }


def _is_source_extracted_ci(finding: Finding) -> bool:
    if finding.category != "contraindication":
        return False
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return str(criterion_id).startswith("crit_src_")


def _is_legacy_ace_pregnancy(finding: Finding) -> bool:
    med = str(finding.medication or finding.display_name or "").lower()
    if "lisinopril" not in med and "enalapril" not in med:
        return False
    matched = str((finding.extra or {}).get("matched_condition") or "").lower()
    text = " ".join([
        matched,
        str(finding.rationale or "").lower(),
        str(finding.recommendation or "").lower(),
    ])
    return "pregnancy" in text


@pytest.fixture
def source_extracted_ci_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )
    build_dailymed_ci_snapshot(
        ingredient_name="lisinopril",
        subject_codes=ace_inhibitor_subject_codes(),
        condition_id="pregnancy",
        condition_match_tokens=pregnancy_condition_tokens(),
        applicability=pregnancy_applicability(),
        trigger_id="pregnancy",
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1E legacy parity fixture snapshot",
        validation_record_id="val_phase1e_legacy_parity",
        search_fn=fixture_search_result,
        document_fetcher=fixture_document_fetcher,
        mark_active=True,
    )
    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    yield snapshot
    deactivate_knowledge_snapshot()


def test_source_fidelity_uses_dailymed_span_not_proof_slice_language(
    source_extracted_ci_snapshot,
):
    ci = [
        item for item in source_extracted_ci_snapshot.criteria
        if item.get("criterionType") == "contraindication"
    ]
    assert len(ci) == 1
    criterion = ci[0]
    assert criterion["id"] != "crit_ace_inhibitor_pregnancy"
    assert "Do not use lisinopril during pregnancy" in criterion["sourceLanguage"]
    assert criterion["provenanceClassification"] == "source_extracted"


@patch("backend.services.safety.contraindications._get_label_sections_for_med")
def test_legacy_parity_fires_without_proof_slice_id(
    mock_sections,
    source_extracted_ci_snapshot,
):
    mock_sections.return_value = {
        "contraindications": [CONTRAINDICATIONS_TEXT],
    }
    patient = {"pregnant": True, "age": 28}
    meds = [_lisinopril_med()]
    legacy = adapt_contraindication_report(check_contraindications(meds, patient))
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=meds,
        snapshot=source_extracted_ci_snapshot,
    )
    legacy_matches = [item for item in legacy if _is_legacy_ace_pregnancy(item)]
    governed_matches = [item for item in governed if _is_source_extracted_ci(item)]
    assert legacy_matches
    assert governed_matches
    assert governed_matches[0].finding_id != "crit_ace_inhibitor_pregnancy"


def test_governed_skips_when_not_pregnant(source_extracted_ci_snapshot):
    findings = evaluate_governed_criteria(
        patient={"age": 28},
        medications=[_lisinopril_med()],
        snapshot=source_extracted_ci_snapshot,
    )
    assert findings == []
