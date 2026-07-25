"""Slice 2 tests — pregnancy contraindication and warfarin+NSAID interaction family."""

from __future__ import annotations

from unittest.mock import patch

from backend.services.intelligence.families.contraindications import is_contraindication_family_finding
from backend.services.intelligence.context import ClinicalIntelligenceContext
from backend.services.intelligence.legacy_adapter import LegacyClinicalBundle
from backend.services.intelligence.pipeline import ClinicalIntelligencePipeline
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)


def _lisinopril_med():
    return {
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 20 mg",
        "rxcui": "29046",
        "related": {"IN": ["lisinopril"]},
    }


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


def test_contraindication_family_pregnancy_via_pipeline_stage():
    from backend.services.intelligence.stages.contraindications import run_contraindication_stage

    patient = {"pregnant": True, "age": 28}
    medications = [_lisinopril_med()]
    findings, report = run_contraindication_stage(
        patient=patient,
        medications=medications,
    )
    assert report["contraindication_count"] >= 1
    assert any(finding.finding_id == "crit_ace_inhibitor_pregnancy" for finding in findings)


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_interaction_stage_warfarin_nsaid(mock_labels):
    from backend.services.intelligence.stages.interactions import run_interaction_stage

    def _labels(ingredient: str) -> dict:
        if ingredient == "warfarin":
            return {
                "drug_interactions": (
                    "Concomitant use of NSAIDs such as ibuprofen increases bleeding risk "
                    "in patients receiving warfarin."
                ),
            }
        if ingredient == "ibuprofen":
            return {
                "drug_interactions": (
                    "Concomitant use of warfarin increases bleeding risk when combined with ibuprofen."
                ),
            }
        return {}

    mock_labels.side_effect = _labels
    medications = _warfarin_ibuprofen_meds()
    findings, report = run_interaction_stage(medications=medications)
    assert report["interaction_count"] >= 1
    assert len(findings) >= 1
    assert any(finding.finding_id == "crit_warfarin_nsaid_bleeding" for finding in findings)
    warfarin_finding = next(
        finding for finding in findings if finding.finding_id == "crit_warfarin_nsaid_bleeding"
    )
    assert "warfarin" in (warfarin_finding.extra.get("ingredients") or [])
    assert "ibuprofen" in (warfarin_finding.extra.get("ingredients") or [])


def test_pipeline_merge_preserves_parity_for_slice2_workflows():
    ci_snapshot = activate_knowledge_snapshot("snap_2026_07_contraindications_v1")
    interaction_snapshot = activate_knowledge_snapshot("snap_2026_07_interactions_v1")
    try:
        del interaction_snapshot  # active pointer uses last activated; run separately below
    finally:
        deactivate_knowledge_snapshot()

    ci_snapshot = activate_knowledge_snapshot("snap_2026_07_contraindications_v1")
    try:
        patient = {"pregnant": True, "age": 28}
        medications = [_lisinopril_med()]
        pipeline = ClinicalIntelligencePipeline()
        result = pipeline.run(
            ClinicalIntelligenceContext(
                normalized_result={"medications": medications},
                patient=patient,
                medications=medications,
            ),
            legacy_bundle=LegacyClinicalBundle(
                medication_safety_report_full={"findings": []},
                dose_adjustment_report={},
                lactation_report={"findings": []},
                pregnancy_report={"findings": []},
                deprescribing_report={"findings": []},
                geriatric_safety_report={"findings": []},
                guideline_report={"findings": []},
                patient=patient,
                medications=medications,
            ),
        )
        pregnancy_findings = [
            finding for finding in result.findings
            if finding.finding_id == "crit_ace_inhibitor_pregnancy"
            or (
                is_contraindication_family_finding(finding)
                and (finding.extra or {}).get("matched_condition") == "pregnancy"
            )
        ]
        assert len(pregnancy_findings) >= 1
    finally:
        deactivate_knowledge_snapshot()

    with patch("backend.services.clinical.interaction_detection.get_openfda_label_sections") as mock_labels:
        def _labels(ingredient: str) -> dict:
            if ingredient == "warfarin":
                return {
                    "drug_interactions": (
                        "Concomitant use of NSAIDs such as ibuprofen increases bleeding risk "
                        "in patients receiving warfarin."
                    ),
                }
            if ingredient == "ibuprofen":
                return {
                    "drug_interactions": (
                        "Concomitant use of warfarin increases bleeding risk when combined with ibuprofen."
                    ),
                }
            return {}

        mock_labels.side_effect = _labels
        medications = _warfarin_ibuprofen_meds()
        pipeline = ClinicalIntelligencePipeline()
        result = pipeline.run(
            ClinicalIntelligenceContext(
                normalized_result={"medications": medications},
                patient={},
                medications=medications,
            ),
            legacy_bundle=LegacyClinicalBundle(
                medication_safety_report_full={"findings": []},
                dose_adjustment_report={},
                lactation_report={"findings": []},
                pregnancy_report={"findings": []},
                deprescribing_report={"findings": []},
                geriatric_safety_report={"findings": []},
                guideline_report={"findings": []},
                patient={},
                medications=medications,
            ),
        )
        warfarin_findings = [
            finding for finding in result.findings if finding.finding_id == "crit_warfarin_nsaid_bleeding"
        ]
        assert len(warfarin_findings) == 1
        assert warfarin_findings[0].extra.get("why")
        assert result.interaction_report["interaction_count"] >= 1
