"""Phase 1D — renal contraindication vertical slice parity tests."""

import os
import tempfile

import pytest

_TEST_DB = os.path.join(tempfile.gettempdir(), "openrx_test_phase1d_renal.db")
os.environ["OPENRX_DOSE_RULES_DB"] = _TEST_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.services.dosing import build_dose_adjustment_report
from backend.services.findings.adapters import adapt_renal_dose_report
from backend.services.findings.clinical_bundle import build_clinical_analysis_bundle
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.renal_parity import compare_renal_metformin_parity
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


@pytest.fixture
def renal_snapshot_active():
    snapshot = activate_knowledge_snapshot("snap_2026_07_renal_v1")
    assert snapshot is not None
    assert snapshot.snapshot_id == "snap_2026_07_renal_v1"
    assert len(snapshot.evidence) == 1
    yield snapshot
    deactivate_knowledge_snapshot()


def test_production_snapshot_has_metformin_criterion(renal_snapshot_active):
    criterion_ids = {item["id"] for item in renal_snapshot_active.criteria}
    assert "crit_metformin_egfr30" in criterion_ids


def test_governed_metformin_fires_with_dailymed_evidence(renal_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 25}},
        medications=[{"generic_name": "metformin", "rxcui": "6809"}],
        snapshot=renal_snapshot_active,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_id == "crit_metformin_egfr30"
    assert finding.severity == "high"
    assert finding.evidence[0].reference_url.startswith("https://dailymed")
    assert "contraindicated" in finding.evidence[0].citation.lower()


def test_governed_requires_metformin_on_regimen(renal_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 25}},
        medications=[{"generic_name": "lisinopril", "rxcui": "29046"}],
        snapshot=renal_snapshot_active,
    )
    assert findings == []


def test_governed_does_not_fire_when_egfr_above_threshold(renal_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"labs": {"egfr": 45}},
        medications=[{"generic_name": "metformin", "rxcui": "6809"}],
        snapshot=renal_snapshot_active,
    )
    assert findings == []


def test_renal_parity_metformin_contraindicated(renal_snapshot_active):
    seed_label_fixtures()
    patient = {"age": 75, "sex": "male", "labs": {"egfr": 25}}
    meds = [_med("Metformin 500 mg daily", "metformin")]
    dose_report = build_dose_adjustment_report(meds, patient)
    legacy = adapt_renal_dose_report(dose_report)
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=meds,
        snapshot=renal_snapshot_active,
    )
    report = compare_renal_metformin_parity(
        legacy_findings=legacy,
        governed_findings=governed,
        patient=patient,
    )
    assert report["legacy_fired"] is True
    assert report["governed_fired"] is True
    assert report["parity"] is True
    assert report["severity_match"] is True


def test_renal_parity_no_contraindication_when_egfr_ok(renal_snapshot_active):
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 45}}
    meds = [_med("Metformin 1000 mg tablet twice daily", "metformin")]
    dose_report = build_dose_adjustment_report(meds, patient)
    legacy = adapt_renal_dose_report(dose_report)
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=meds,
        snapshot=renal_snapshot_active,
    )
    report = compare_renal_metformin_parity(
        legacy_findings=legacy,
        governed_findings=governed,
        patient=patient,
    )
    assert report["legacy_fired"] is False
    assert report["governed_fired"] is False
    assert report["parity"] is True


def test_governed_clinical_finding_includes_structured_criterion(renal_snapshot_active):
    patient = {"labs": {"egfr": 28}}
    meds = [_med("Metformin 500 mg daily", "metformin")]
    governed = evaluate_governed_criteria(
        patient=patient,
        medications=meds,
        snapshot=renal_snapshot_active,
    )
    catalog = build_findings_catalog_from_findings(governed)
    bundle = build_clinical_analysis_bundle({
        "findings_catalog": catalog,
        "patient": patient,
    })
    clinical = [
        item for item in bundle["clinical_findings"]
        if item.get("structuredCriterionId") == "crit_metformin_egfr30"
    ]
    assert len(clinical) == 1
    assert clinical[0]["evidence"][0]["canonicalUrl"].startswith("https://dailymed")
    assert clinical[0]["recommendation"]["clinicianPrompt"]
