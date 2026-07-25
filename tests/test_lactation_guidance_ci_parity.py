"""Parity tests — Clinical Intelligence lactation guidance family sole producer."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path
from unittest.mock import patch

from backend.models.finding import Evidence, Finding
from backend.services.clinical.lactation_detection import (
    classify_guidance_scope,
    classify_guidance_theme,
    consolidate_lactation_findings,
    detect_lactation_guidance,
    is_medication_prohibited_lactation_entry,
)
from backend.services.intelligence.families.lactation_guidance import (
    EMPTY_LACTATION_REPORT,
    evaluate_lactation_guidance_findings,
    is_lactation_guidance_family_finding,
)
from backend.services.intelligence.stages.merge import merge_findings
from backend.services.policy.engine import PolicyEngine
from tests.med_fixtures import test_med as _med


def _entry_signature(entry: dict) -> tuple:
    return (
        entry.get("medication"),
        entry.get("match_type"),
        entry.get("rule_id"),
        entry.get("severity"),
    )


def _assert_ci_metadata(findings: list[Finding]):
    for finding in findings:
        assert finding.engine == "clinical_intelligence"
        assert finding.category == "lactation"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "lactation_guidance"


def test_ci_missing_breastfeeding_negative_control():
    _, report = evaluate_lactation_guidance_findings(
        patient={"breastfeeding": False},
        medications=[_med("Lithium 300 mg", "lithium")],
    )
    assert report["lactation_finding_count"] == 0
    assert "breastfeeding" in (report.get("coverage_note") or "").lower()


def test_ci_unresolved_medication_skipped():
    _, report = evaluate_lactation_guidance_findings(
        patient={"breastfeeding": True},
        medications=[{"status": "not_found", "raw_name": "Unknown Drug"}],
    )
    assert report["lactation_finding_count"] == 0


def test_ci_no_lactation_signal_negative_control():
    patient = {"breastfeeding": True}
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        _, report = evaluate_lactation_guidance_findings(
            patient=patient,
            medications=[_med("Lisinopril 10 mg", "lisinopril")],
        )
    assert report["lactation_finding_count"] == 0


def test_ci_lactmed_only_finding():
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg capsule", "lithium")]
    lactmed = {
        "found": True,
        "summary_of_use": "Monitor the infant for signs of lithium toxicity while breastfeeding.",
        "summary_excerpt": "Monitor the infant for signs of lithium toxicity while breastfeeding.",
        "severity": "high",
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501922/",
        "relative_infant_dose_percent": 27,
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=lactmed,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        findings, report = evaluate_lactation_guidance_findings(patient=patient, medications=meds)
    assert report["lactation_finding_count"] == 1
    assert report["findings"][0]["match_type"] == "lactmed_record"
    assert classify_guidance_theme(report["findings"][0]) == "monitor_infant"
    assert findings[0].extra.get("relative_infant_dose_percent") == 27
    _assert_ci_metadata(findings)


def test_ci_mothertobaby_only_finding():
    patient = {"breastfeeding": True}
    meds = [_med("Codeine 30 mg", "codeine")]
    mtb = {
        "found": True,
        "breastfeeding_summary": "Avoid breastfeeding while using codeine due to infant morphine exposure risk.",
        "breastfeeding_excerpt": "Avoid breastfeeding while using codeine due to infant morphine exposure risk.",
        "breastfeeding_severity": "high",
        "reference_url": "https://mothertobaby.org/fact-sheets/codeine/",
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        findings, report = evaluate_lactation_guidance_findings(patient=patient, medications=meds)
    assert report["lactation_finding_count"] == 1
    assert report["findings"][0]["match_type"] == "mothertobaby_record"
    assert classify_guidance_theme(report["findings"][0]) == "avoid_breastfeeding"
    assert classify_guidance_scope(report["findings"][0]) == "breastfeeding_management"
    _assert_ci_metadata(findings)


def test_ci_dailymed_label_only_finding():
    patient = {"breastfeeding": True}
    meds = [_med("TMP-SMX DS", "sulfamethoxazole")]
    sections = {
        "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=abc",
        "lactation": [
            "TMP-SMX is excreted into human milk. Potential for serious adverse reactions in nursing infants."
        ],
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value=sections,
    ):
        findings, report = evaluate_lactation_guidance_findings(patient=patient, medications=meds)
    assert report["lactation_finding_count"] == 1
    assert report["findings"][0]["match_type"] == "label_lactation"
    _assert_ci_metadata(findings)


def test_ci_rag_only_finding():
    patient = {"breastfeeding": True}
    meds = [_med("Metronidazole 500 mg", "metronidazole")]
    rag = {
        "source": "Guideline evidence",
        "reference_url": "https://example.org/lactation/metronidazole",
        "excerpt": "Monitor the infant for diarrhea while breastfeeding during maternal metronidazole therapy.",
        "document_title": "Lactation guidance",
        "similarity": 0.91,
        "guideline_id": "lactation_metronidazole",
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=rag,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        findings, report = evaluate_lactation_guidance_findings(patient=patient, medications=meds)
    assert report["lactation_finding_count"] == 1
    assert report["findings"][0]["match_type"] == "guideline_rag"
    _assert_ci_metadata(findings)


def test_ci_consolidates_same_signal_from_multiple_sources():
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg", "lithium")]
    lactmed = {
        "found": True,
        "summary_excerpt": "Monitor the infant for lithium toxicity while breastfeeding.",
        "severity": "high",
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501922/",
    }
    mtb = {
        "found": True,
        "breastfeeding_summary": "Monitor the infant for toxicity while breastfeeding.",
        "breastfeeding_excerpt": "Monitor the infant for toxicity while breastfeeding.",
        "breastfeeding_severity": "moderate",
        "reference_url": "https://mothertobaby.org/fact-sheets/lithium/",
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=lactmed,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        legacy = detect_lactation_guidance(meds, patient)
        findings, report = evaluate_lactation_guidance_findings(patient=patient, medications=meds)
    assert legacy["lactation_finding_count"] >= 2
    assert report["lactation_finding_count"] == 1
    assert report["findings"][0]["primary_source"] == "lactmed_record"
    assert len(report["findings"][0].get("supporting_sources") or []) >= 2
    assert findings[0].extra.get("primary_source") == "lactmed_record"
    _assert_ci_metadata(findings)


def test_ci_interrupt_breastfeeding_theme():
    entry = {
        "recommendation": "Temporarily interrupt breastfeeding during maternal therapy and pump/discard milk.",
    }
    assert classify_guidance_theme(entry) == "interrupt_breastfeeding"


def test_ci_timing_relative_to_feeds_theme():
    entry = {"recommendation": "Administer dose immediately after breastfeeding to minimize infant exposure."}
    assert classify_guidance_theme(entry) == "timing_feeds"


def test_ci_milk_supply_monitoring_theme():
    entry = {"recommendation": "Monitor maternal milk supply while on therapy."}
    assert classify_guidance_theme(entry) == "monitor_milk_supply"


def test_ci_conflicting_recommendations_marked_review():
    patient = {"breastfeeding": True}
    meds = [_med("Drug X", "drugx")]
    rag = {
        "source": "Guideline evidence",
        "reference_url": "https://example.org/lactation/drugx",
        "excerpt": "Limited data; use caution while breastfeeding.",
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=rag,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        findings, _ = evaluate_lactation_guidance_findings(patient=patient, medications=meds)
    assert findings[0].extra.get("clinical_interpretation") == "review"


def test_ci_filters_medication_prohibited_without_breastfeeding_context():
    entries = [
        {
            "medication": "methotrexate",
            "recommendation": "This medication is contraindicated in patients with severe renal disease.",
            "match_type": "guideline_rag",
            "rule_id": "rag_lactation_methotrexate",
        }
    ]
    assert is_medication_prohibited_lactation_entry(entries[0])
    assert consolidate_lactation_findings(entries) == []


def test_ci_distinguishes_avoid_breastfeeding_from_medication_avoid():
    breastfeeding_entry = {
        "recommendation": "Avoid breastfeeding while taking codeine.",
    }
    assert classify_guidance_scope(breastfeeding_entry) == "breastfeeding_management"
    assert classify_guidance_theme(breastfeeding_entry) == "avoid_breastfeeding"


def test_ci_evidence_provenance_preserved():
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg", "lithium")]
    lactmed = {
        "found": True,
        "summary_excerpt": "Monitor the infant for toxicity while breastfeeding.",
        "severity": "high",
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501922/",
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=lactmed,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        findings, report = evaluate_lactation_guidance_findings(patient=patient, medications=meds)
    assert findings[0].evidence
    assert report["findings"][0]["reference_url"]


def test_policy_preserves_lactation_findings():
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg", "lithium")]
    lactmed = {
        "found": True,
        "summary_excerpt": "Monitor the infant for toxicity while breastfeeding.",
        "severity": "high",
        "reference_url": "https://www.ncbi.nlm.nih.gov/books/NBK501922/",
    }
    with patch(
        "backend.services.clinical.lactation_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_lactmed_record",
        return_value=lactmed,
    ), patch(
        "backend.services.clinical.lactation_detection.fetch_mothertobaby_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.lactation_detection._get_label_sections_for_med",
        return_value={},
    ):
        findings, _ = evaluate_lactation_guidance_findings(patient=patient, medications=meds)
    ranked = PolicyEngine().apply(findings).findings
    assert len(ranked) == 1


def test_merge_replaces_legacy_lactation_findings():
    evidence = [Evidence(source="LactMed", source_type="retrieved", reference_url="https://lactmed")]
    legacy = Finding(
        category="lactation",
        severity="high",
        recommendation="Monitor infant",
        rationale="breastfeeding",
        evidence=evidence,
        confidence="high",
        medication="lithium",
        finding_id="legacy-lactation-1",
        engine="lactation",
        legacy_finding_type="lactation_safety",
    )
    ci = Finding(
        category="lactation",
        severity="high",
        recommendation="Monitor infant",
        rationale="breastfeeding",
        evidence=evidence,
        confidence="high",
        medication="lithium",
        finding_id="LACTMED_LITHIUM",
        engine="clinical_intelligence",
        extra={"finding_family": "lactation_guidance", "producer": "clinical_intelligence"},
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        lactation_guidance_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].engine == "clinical_intelligence"
    assert is_lactation_guidance_family_finding(legacy)


def test_generator_stubs_lactation_before_legacy_adapter():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "EMPTY_LACTATION_REPORT" in source
    assert "lactation_report = dict(EMPTY_LACTATION_REPORT)" in source
    assert "ci_result.lactation_report" in source


def test_empty_lactation_report_shape():
    assert EMPTY_LACTATION_REPORT["lactation_finding_count"] == 0
    assert EMPTY_LACTATION_REPORT["findings"] == []


def test_ci_family_imports_neutral_detection_only():
    source = inspect.getsource(
        __import__(
            "backend.services.intelligence.families.lactation_guidance",
            fromlist=["evaluate_lactation_guidance_findings"],
        )
    )
    assert "clinical.lactation_detection" in source
    assert "safety.lactation" not in source


def test_legacy_safety_lactation_producer_removed():
    safety_pkg = Path(__file__).resolve().parents[1] / "backend" / "services" / "safety"
    assert not (safety_pkg / "lactation.py").exists()


def test_legacy_producer_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            (
                r"safety\.lactation|"
                r"check_lactation_safety"
            ),
            "--glob",
            "*.py",
            str(repo_root / "backend"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in (result.stdout or "").splitlines() if line.strip()]
    assert matches == []


def test_build_lactation_report_absent_from_adjustments():
    adjustments = importlib.import_module("backend.services.dosing.adjustments")
    assert not hasattr(adjustments, "build_lactation_report")
