"""Phase 1E — ACE inhibitor + pregnancy contraindication vertical slice parity tests."""

from unittest.mock import patch

import pytest

from backend.services.findings.adapters import adapt_contraindication_report
from backend.services.findings.clinical_bundle import build_clinical_analysis_bundle
from backend.services.knowledge.contraindication_parity import (
    compare_ace_pregnancy_parity,
    compare_thiazide_anuria_parity,
)
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
from backend.services.clinical.contraindication_detection import detect_contraindications

LISINOPRIL_LABEL = {
    "contraindications": [
        "Do not use lisinopril during pregnancy. "
        "Drugs that act directly on the renin-angiotensin system can cause injury and death to the developing fetus."
    ],
    "boxed_warning": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-lisinopril",
}


@pytest.fixture
def contraindication_snapshot_active():
    snapshot = activate_knowledge_snapshot("snap_2026_07_contraindications_v1")
    assert snapshot is not None
    yield snapshot
    deactivate_knowledge_snapshot()


def _lisinopril_med():
    return {
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 20 mg",
        "rxcui": "29046",
        "related": {"IN": ["lisinopril"]},
        "related_concepts": ["ACE Inhibitor"],
    }


def test_governed_ace_pregnancy_fires_with_evidence(contraindication_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"pregnant": True, "age": 28},
        medications=[_lisinopril_med()],
        snapshot=contraindication_snapshot_active,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_id == "crit_ace_inhibitor_pregnancy"
    assert finding.severity == "high"
    assert finding.extra.get("matched_condition") == "pregnancy"
    assert "pregnancy" in finding.evidence[0].citation.lower()


def test_governed_skips_when_not_pregnant(contraindication_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"age": 28},
        medications=[_lisinopril_med()],
        snapshot=contraindication_snapshot_active,
    )
    assert findings == []


def test_governed_skips_implausible_pregnancy_age(contraindication_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"pregnant": True, "age": 60},
        medications=[_lisinopril_med()],
        snapshot=contraindication_snapshot_active,
    )
    assert findings == []


def test_governed_requires_ace_inhibitor_on_regimen(contraindication_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"pregnant": True, "age": 28},
        medications=[{
            "status": "found",
            "generic_name": "metformin",
            "rxcui": "6809",
        }],
        snapshot=contraindication_snapshot_active,
    )
    assert findings == []


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_contraindication_parity_ace_pregnancy(mock_sections, contraindication_snapshot_active):
    mock_sections.return_value = LISINOPRIL_LABEL
    patient = {"pregnant": True, "age": 28}
    meds = [_lisinopril_med()]
    legacy = adapt_contraindication_report(detect_contraindications(meds, patient))
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=meds,
        snapshot=contraindication_snapshot_active,
    )
    report = compare_ace_pregnancy_parity(
        legacy_findings=legacy,
        governed_findings=governed,
    )
    assert report["legacy_fired"] is True
    assert report["governed_fired"] is True
    assert report["parity"] is True
    assert report["severity_match"] is True


def test_governed_clinical_finding_includes_pregnancy_trigger(contraindication_snapshot_active):
    patient = {"pregnant": True, "age": 32}
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=[_lisinopril_med()],
        snapshot=contraindication_snapshot_active,
    )
    catalog = build_findings_catalog_from_findings(governed)
    bundle = build_clinical_analysis_bundle({
        "findings_catalog": catalog,
        "patient": patient,
    })
    clinical = [
        item for item in bundle["clinical_findings"]
        if item.get("structuredCriterionId") == "crit_ace_inhibitor_pregnancy"
    ]
    assert len(clinical) == 1
    assert clinical[0]["recommendation"]["clinicianPrompt"]
    assert any(fact["type"] == "medication" for fact in clinical[0]["patientFacts"])


def _hctz_med():
    return {
        "status": "found",
        "generic_name": "hydrochlorothiazide",
        "raw_name": "HCTZ 25 mg",
        "rxcui": "5487",
        "related": {"IN": ["hydrochlorothiazide"]},
        "related_concepts": ["Thiazide Diuretic"],
    }


def test_governed_thiazide_anuria_fires_with_evidence(contraindication_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"conditions": ["Anuria"]},
        medications=[_hctz_med()],
        snapshot=contraindication_snapshot_active,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_id == "crit_thiazide_anuria"
    assert finding.severity == "high"
    assert finding.extra.get("matched_condition") == "anuria"
    assert "anuria" in finding.evidence[0].citation.lower()


def test_governed_thiazide_skips_without_anuria(contraindication_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"conditions": ["Hypertension"]},
        medications=[_hctz_med()],
        snapshot=contraindication_snapshot_active,
    )
    assert findings == []


@patch("backend.services.clinical.contraindication_detection._get_label_sections_for_med")
def test_contraindication_parity_thiazide_anuria(mock_sections, contraindication_snapshot_active):
    mock_sections.return_value = {}
    patient = {"conditions": ["Anuria"]}
    meds = [_hctz_med()]
    legacy = adapt_contraindication_report(detect_contraindications(meds, patient))
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=meds,
        snapshot=contraindication_snapshot_active,
    )
    report = compare_thiazide_anuria_parity(
        legacy_findings=legacy,
        governed_findings=governed,
    )
    assert report["legacy_fired"] is True
    assert report["governed_fired"] is True
    assert report["parity"] is True
    assert report["severity_match"] is True
