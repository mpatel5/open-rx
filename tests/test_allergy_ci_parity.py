"""Parity tests — Clinical Intelligence allergy family sole producer."""

from __future__ import annotations

from unittest.mock import patch

from backend.services.findings.adapters import adapt_allergy_report
from backend.services.intelligence.families.allergies import evaluate_allergy_findings
from backend.services.intelligence.stages.merge import merge_findings
from backend.services.safety.allergies import check_allergy_conflicts
from tests.test_allergy_conflicts import (
    AMOXICILLIN_LABEL,
    AMOXICILLIN_MEDLINEPLUS,
    CEPHALEXIN_LABEL,
    LABETALOL_LABEL,
)


def _legacy_allergy_findings(
    *,
    patient: dict,
    medications: list[dict],
    dailymed_cache: dict | None = None,
    label_sections_cache: dict | None = None,
):
    report = check_allergy_conflicts(
        medications,
        patient.get("allergies") or [],
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )
    return adapt_allergy_report(report), report


def _ci_allergy_findings(
    *,
    patient: dict,
    medications: list[dict],
    dailymed_cache: dict | None = None,
    label_sections_cache: dict | None = None,
):
    return evaluate_allergy_findings(
        patient=patient,
        medications=medications,
        dailymed_cache=dailymed_cache,
        label_sections_cache=label_sections_cache,
    )


def _parity_signature(finding) -> tuple:
    extra = finding.extra or {}
    return (
        finding.finding_id,
        finding.severity,
        (finding.medication or "").lower(),
        finding.match_type,
        finding.rationale,
        bool(extra.get("allergy_caution")),
        finding.recommendation,
    )


def assert_allergy_parity(
    *,
    patient: dict,
    medications: list[dict],
    label_sections_cache: dict | None = None,
) -> None:
    legacy_findings, legacy_report = _legacy_allergy_findings(
        patient=patient,
        medications=medications,
        label_sections_cache=label_sections_cache,
    )
    ci_findings, ci_report = _ci_allergy_findings(
        patient=patient,
        medications=medications,
        label_sections_cache=label_sections_cache,
    )
    assert sorted(_parity_signature(f) for f in legacy_findings) == sorted(
        _parity_signature(f) for f in ci_findings
    )
    assert legacy_report["allergy_conflict_count"] == ci_report["allergy_conflict_count"]
    assert legacy_report["allergy_caution_count"] == ci_report["allergy_caution_count"]
    for finding in ci_findings:
        assert finding.engine == "clinical_intelligence"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "allergy"


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_ci_parity_ingredient_allergy_label(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = CEPHALEXIN_LABEL
    mock_openfda.return_value = {}
    patient = {"allergies": ["Penicillin"]}
    medications = [{
        "status": "found",
        "generic_name": "cephalexin",
        "raw_name": "Keflex",
        "rxcui": "197381",
        "related": {"IN": ["cephalexin"]},
        "related_concepts": ["Cephalosporin Antibacterial", "Drug Hypersensitivity"],
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        assert_allergy_parity(
            patient=patient,
            medications=medications,
        )


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_ci_parity_cross_reactivity_medlineplus(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = AMOXICILLIN_LABEL
    mock_openfda.return_value = {}
    patient = {"allergies": ["Penicillin"]}
    medications = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial", "Drug Hypersensitivity"],
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        assert_allergy_parity(patient=patient, medications=medications)


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_ci_parity_direct_ingredient_match(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = {}
    mock_openfda.return_value = {}
    patient = {"allergies": ["Amoxicillin"]}
    medications = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial"],
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"amoxicillin"}, {"amoxicillin", "penicillin", "penicillins"}, set()),
    ):
        assert_allergy_parity(patient=patient, medications=medications)


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_ci_parity_negative_control(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = LABETALOL_LABEL
    mock_openfda.return_value = {}
    patient = {"allergies": ["Penicillin G Sodium"]}
    medications = [{
        "status": "found",
        "generic_name": "labetalol",
        "raw_name": "Labetalol Hydrochloride 200 mg",
        "rxcui": "6185",
        "related": {"IN": ["labetalol"]},
        "related_concepts": ["Beta-Adrenergic Blocker", "Drug Hypersensitivity"],
        "ingredient_rxcuis": ["6185"],
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=(
            {"penicillin"},
            {"penicillin", "penicillins", "penicillin antibacterial"},
            {"7980"},
        ),
    ):
        assert_allergy_parity(patient=patient, medications=medications)


def test_ci_parity_empty_allergies():
    patient = {"allergies": []}
    medications = [{
        "status": "found",
        "generic_name": "aspirin",
        "raw_name": "Aspirin",
        "related": {"IN": ["aspirin"]},
    }]
    assert_allergy_parity(patient=patient, medications=medications)


def test_merge_replaces_legacy_allergy_findings():
    from backend.models.finding import Evidence, Finding

    evidence = [Evidence(source="DailyMed", source_type="label", reference_url="https://example.com")]
    legacy = Finding(
        category="allergy",
        severity="high",
        recommendation="Review allergy cross-reactivity.",
        rationale="Penicillin",
        evidence=evidence,
        confidence="high",
        medication="Keflex",
        finding_id="legacy-allergy-1",
    )
    ci = Finding(
        category="allergy",
        severity="high",
        recommendation="Review allergy cross-reactivity.",
        rationale="Penicillin",
        evidence=evidence,
        confidence="high",
        medication="Keflex",
        finding_id="ci-allergy-1",
        engine="clinical_intelligence",
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        allergy_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].finding_id == "ci-allergy-1"
    assert merged[0].engine == "clinical_intelligence"


def test_generator_does_not_import_legacy_allergy_producer():
    import inspect

    from backend.services.reports import generator

    source = inspect.getsource(generator._run_regimen_safety_checks)
    assert "check_allergy_conflicts" not in source
    assert "allergy_report" not in source
