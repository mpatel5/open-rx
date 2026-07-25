"""Phase 1D — source fidelity vs legacy parity for dual-label DDI."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from backend.models.finding import Finding
from backend.services.findings.adapters import adapt_interaction_report
from backend.services.knowledge.dailymed_ddi_snapshot_pipeline import build_dailymed_ddi_snapshot
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.clinical.interaction_detection import detect_interactions
from tests.phase1d_ddi_fixtures import (
    IBUPROFEN_DRUG_INTERACTIONS,
    SNAPSHOT_ID,
    WARFARIN_DRUG_INTERACTIONS,
    fixture_object_document_fetcher,
    fixture_search_result,
    fixture_subject_document_fetcher,
    nsaid_object_codes,
    object_interactant_tokens,
    subject_interactant_tokens,
    warfarin_subject_codes,
)


def _warfarin_ibuprofen_meds():
    return [
        {
            "status": "found",
            "raw_name": "Warfarin 5 mg daily",
            "generic_name": "warfarin",
            "rxcui": "11289",
            "related": {"IN": ["warfarin"]},
        },
        {
            "status": "found",
            "raw_name": "Ibuprofen 400 mg TID",
            "generic_name": "ibuprofen",
            "rxcui": "5640",
            "related": {"IN": ["ibuprofen"]},
        },
    ]


def _is_source_extracted_ddi(finding: Finding) -> bool:
    if finding.category != "drug_interaction":
        return False
    criterion_id = (finding.extra or {}).get("structured_criterion_id") or finding.finding_id
    return str(criterion_id).startswith("crit_src_")


def _is_legacy_warfarin_nsaid(finding: Finding) -> bool:
    tokens = {
        str(finding.medication or "").lower(),
        str((finding.extra or {}).get("drug1") or "").lower(),
        str((finding.extra or {}).get("drug2") or "").lower(),
    }
    for med in finding.medications or []:
        tokens.add(str(med).lower())
    blob = " ".join(tokens)
    return "warfarin" in blob and "ibuprofen" in blob


@pytest.fixture
def source_extracted_ddi_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "backend.services.knowledge.source_snapshot_builder._SNAPSHOT_ROOT",
        tmp_path,
    )
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._SNAPSHOT_ROOT",
        tmp_path,
    )
    build_dailymed_ddi_snapshot(
        subject_ingredient="warfarin",
        subject_codes=warfarin_subject_codes(),
        object_ingredient="ibuprofen",
        object_codes=nsaid_object_codes(),
        subject_interactant_tokens=subject_interactant_tokens(),
        object_interactant_tokens=object_interactant_tokens(),
        snapshot_id=SNAPSHOT_ID,
        description="Phase 1D legacy parity fixture snapshot",
        validation_record_id="val_phase1d_legacy_parity",
        subject_search_fn=fixture_search_result,
        subject_document_fetcher=fixture_subject_document_fetcher,
        object_search_fn=fixture_search_result,
        object_document_fetcher=fixture_object_document_fetcher,
        mark_active=True,
    )
    snapshot = activate_knowledge_snapshot(SNAPSHOT_ID)
    assert snapshot is not None
    yield snapshot
    deactivate_knowledge_snapshot()


def test_source_fidelity_uses_dailymed_span_not_proof_slice_language(
    source_extracted_ddi_snapshot,
):
    ddi = [
        item for item in source_extracted_ddi_snapshot.criteria
        if item.get("criterionType") == "drug_interaction"
    ]
    assert len(ddi) == 1
    criterion = ddi[0]
    assert criterion["id"] != "crit_warfarin_nsaid_bleeding"
    assert "bleeding" in criterion["sourceLanguage"].lower()
    assert criterion["provenanceClassification"] == "source_extracted"
    provenance = criterion["sourceProvenance"]
    assert provenance["sourceSpanOriginal"] in criterion["sourceLanguage"]
    assert provenance["companionLabelSetId"]


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_legacy_parity_fires_without_proof_slice_id(
    mock_labels,
    source_extracted_ddi_snapshot,
):
    def _labels(ingredient: str) -> dict:
        if ingredient == "warfarin":
            return {"drug_interactions": WARFARIN_DRUG_INTERACTIONS}
        if ingredient == "ibuprofen":
            return {"drug_interactions": IBUPROFEN_DRUG_INTERACTIONS}
        return {}

    mock_labels.side_effect = _labels
    meds = _warfarin_ibuprofen_meds()
    legacy = adapt_interaction_report(detect_interactions(meds))
    governed = evaluate_governed_criteria(
        patient={},
        medications=meds,
        snapshot=source_extracted_ddi_snapshot,
    )
    legacy_matches = [item for item in legacy if _is_legacy_warfarin_nsaid(item)]
    governed_matches = [item for item in governed if _is_source_extracted_ddi(item)]
    assert legacy_matches
    assert governed_matches
    assert governed_matches[0].finding_id != "crit_warfarin_nsaid_bleeding"


def test_governed_requires_both_agents(source_extracted_ddi_snapshot):
    findings = evaluate_governed_criteria(
        patient={},
        medications=[_warfarin_ibuprofen_meds()[0]],
        snapshot=source_extracted_ddi_snapshot,
    )
    assert findings == []
