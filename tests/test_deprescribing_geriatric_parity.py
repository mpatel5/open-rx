"""Parity tests for deprescribing and geriatric governed catalog slices."""

from backend.services.findings.adapters import (
    adapt_deprescribing_report,
    adapt_geriatric_safety_report,
)
from backend.services.knowledge.deprescribing_parity import compare_beers_benzodiazepine_parity
from backend.services.knowledge.geriatric_parity import compare_long_acting_benzodiazepine_parity
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.intelligence.families.deprescribing import build_deprescribing_report
from backend.services.clinical.geriatric_detection import build_geriatric_safety_report


def test_legacy_and_governed_beers_benzodiazepine_parity():
    snapshot = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    assert snapshot is not None
    try:
        patient = {"age": 72}
        medications = [
            {"status": "found", "generic_name": "lorazepam", "related_concepts": ["Benzodiazepine"]},
        ]

        legacy_report = build_deprescribing_report(patient=patient, medications=medications)
        legacy_findings = adapt_deprescribing_report(legacy_report)
        governed_findings = evaluate_governed_criteria(
            patient=patient,
            medications=medications,
            snapshot=snapshot,
        )

        parity = compare_beers_benzodiazepine_parity(
            legacy_findings=legacy_findings,
            governed_findings=governed_findings,
        )
        assert parity["legacy_fired"] is True
        assert parity["governed_fired"] is True
        assert parity["parity"] is True
        assert parity["severity_match"] is True
        assert parity["gaps"] == []
    finally:
        deactivate_knowledge_snapshot()


def test_legacy_and_governed_long_acting_benzodiazepine_parity():
    snapshot = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    assert snapshot is not None
    try:
        patient = {"age": 72}
        medications = [{"status": "found", "generic_name": "diazepam", "rxcui": "3322"}]

        legacy_report = build_geriatric_safety_report(medications, patient)
        legacy_findings = adapt_geriatric_safety_report(legacy_report)
        governed_findings = evaluate_governed_criteria(
            patient=patient,
            medications=medications,
            snapshot=snapshot,
        )

        parity = compare_long_acting_benzodiazepine_parity(
            legacy_findings=legacy_findings,
            governed_findings=governed_findings,
        )
        assert parity["legacy_fired"] is True
        assert parity["governed_fired"] is True
        assert parity["parity"] is True
        assert parity["severity_match"] is True
        assert parity["gaps"] == []
    finally:
        deactivate_knowledge_snapshot()
