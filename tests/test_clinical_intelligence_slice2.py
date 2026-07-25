"""Slice 2 tests — pregnancy contraindication and warfarin+NSAID generic pipeline."""

from __future__ import annotations

from backend.services.intelligence.context import ClinicalIntelligenceContext
from backend.services.intelligence.legacy_adapter import LegacyClinicalBundle
from backend.services.intelligence.pipeline import ClinicalIntelligencePipeline
from backend.services.intelligence.stages.compare import compare_workflows
from backend.services.intelligence.stages.match import match_workflows
from backend.services.knowledge.contraindication_parity import compare_ace_pregnancy_parity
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


def test_generic_pipeline_pregnancy_contraindication():
    ci_snapshot = activate_knowledge_snapshot("snap_2026_07_contraindications_v1")
    try:
        patient = {"pregnant": True, "age": 28}
        medications = [_lisinopril_med()]
        label_sections = {
            "lisinopril": {
                "_setid": "setid-1",
                "contraindications": "Do not use during pregnancy.",
                "pregnancy": "Contraindicated in pregnancy.",
                "_reference_url": "https://dailymed.nlm.nih.gov/",
            }
        }
        match_result = match_workflows(
            patient=patient,
            medications=medications,
            knowledge_bundles=[],
            snapshot=ci_snapshot,
        )
        findings = compare_workflows(match_result)
        assert len(findings) == 1
        assert findings[0].finding_id == "crit_ace_inhibitor_pregnancy"
        assert findings[0].extra.get("knowledge_record_ids") is not None or findings[0].rationale
    finally:
        deactivate_knowledge_snapshot()


def test_generic_pipeline_warfarin_nsaid_interaction():
    interaction_snapshot = activate_knowledge_snapshot("snap_2026_07_interactions_v1")
    try:
        medications = _warfarin_ibuprofen_meds()
        match_result = match_workflows(
            patient={},
            medications=medications,
            knowledge_bundles=[],
            snapshot=interaction_snapshot,
        )
        findings = compare_workflows(match_result)
        assert len(findings) == 1
        assert findings[0].finding_id == "crit_warfarin_nsaid_bleeding"
        assert findings[0].extra.get("drug1") == "warfarin"
        assert findings[0].extra.get("drug2") == "ibuprofen"
    finally:
        deactivate_knowledge_snapshot()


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
            finding for finding in result.findings if finding.finding_id == "crit_ace_inhibitor_pregnancy"
        ]
        assert len(pregnancy_findings) == 1
    finally:
        deactivate_knowledge_snapshot()

    interaction_snapshot = activate_knowledge_snapshot("snap_2026_07_interactions_v1")
    try:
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
    finally:
        deactivate_knowledge_snapshot()
