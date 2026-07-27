"""Phase 1E — warfarin + NSAID interaction vertical slice parity tests."""

from unittest.mock import patch

import pytest

from backend.services.findings.adapters import adapt_interaction_report
from backend.services.findings.clinical_bundle import build_clinical_analysis_bundle
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.interaction_parity import compare_warfarin_nsaid_parity
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
from backend.services.clinical.interaction_detection import detect_interactions

WARFARIN_LABEL = {
    "drug_interactions": (
        "Concomitant use of drugs that affect hemostasis, including NSAIDs "
        "such as ibuprofen, increases the risk of bleeding in patients receiving warfarin."
    ),
    "warnings": "Monitor INR when warfarin is combined with other drugs.",
}

IBUPROFEN_LABEL = {
    "drug_interactions": (
        "Concomitant use of warfarin increases bleeding risk when combined with ibuprofen."
    ),
}


@pytest.fixture
def interaction_snapshot_active():
    from backend.services.knowledge.snapshot import _load_snapshot

    snapshot = _load_snapshot("snap_2026_07_interactions_v1")
    assert snapshot is not None
    yield snapshot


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


def test_governed_warfarin_nsaid_fires_with_dailymed_evidence(interaction_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={},
        medications=_warfarin_ibuprofen_meds(),
        snapshot=interaction_snapshot_active,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_id == "crit_warfarin_nsaid_bleeding"
    assert finding.severity in {"high", "moderate"}
    assert finding.evidence[0].source_type == "dailymed_label"
    assert finding.extra.get("drug1") == "warfarin"
    assert finding.extra.get("drug2") == "ibuprofen"


def test_governed_requires_both_warfarin_and_nsaid(interaction_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={},
        medications=[_warfarin_ibuprofen_meds()[0]],
        snapshot=interaction_snapshot_active,
    )
    assert findings == []


def test_governed_does_not_fire_for_warfarin_plus_non_nsaid(interaction_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={},
        medications=[
            _warfarin_ibuprofen_meds()[0],
            {
                "status": "found",
                "raw_name": "Lisinopril 10 mg daily",
                "generic_name": "lisinopril",
                "rxcui": "29046",
            },
        ],
        snapshot=interaction_snapshot_active,
    )
    assert findings == []


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_interaction_parity_warfarin_ibuprofen(mock_labels, interaction_snapshot_active):
    def _labels(ingredient: str) -> dict:
        if ingredient == "warfarin":
            return WARFARIN_LABEL
        if ingredient == "ibuprofen":
            return IBUPROFEN_LABEL
        return {}

    mock_labels.side_effect = _labels
    meds = _warfarin_ibuprofen_meds()
    legacy = adapt_interaction_report(detect_interactions(meds))
    governed = evaluate_governed_criteria(
        patient={},
        medications=meds,
        snapshot=interaction_snapshot_active,
    )
    report = compare_warfarin_nsaid_parity(
        legacy_findings=legacy,
        governed_findings=governed,
    )
    assert report["legacy_fired"] is True
    assert report["governed_fired"] is True
    assert report["parity"] is True


def test_governed_clinical_finding_includes_interaction_pair(interaction_snapshot_active):
    meds = _warfarin_ibuprofen_meds()
    governed = evaluate_governed_criteria(
        patient={},
        medications=meds,
        snapshot=interaction_snapshot_active,
    )
    catalog = build_findings_catalog_from_findings(governed)
    bundle = build_clinical_analysis_bundle({
        "findings_catalog": catalog,
        "patient": {},
    })
    clinical = [
        item for item in bundle["clinical_findings"]
        if item.get("structuredCriterionId") == "crit_warfarin_nsaid_bleeding"
    ]
    assert len(clinical) == 1
    assert clinical[0]["evidence"][0]["sourceType"] == "dailymed_label"
    assert clinical[0]["recommendation"]["clinicianPrompt"]
