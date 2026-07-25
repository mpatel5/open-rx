"""Tests — Clinical Intelligence interaction family (legacy producer removed)."""

from __future__ import annotations

import inspect
from unittest.mock import patch

from backend.models.finding import Evidence, Finding
from backend.services.findings.adapters import adapt_interaction_report
from backend.services.intelligence.families.interactions import (
    evaluate_interaction_findings,
    is_interaction_family_finding,
)
from backend.services.intelligence.stages.merge import merge_findings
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

ASPIRIN_LABEL = {
    "drug_interactions": (
        "Concomitant use of warfarin increases bleeding risk when combined with aspirin."
    ),
}

SIMVASTATIN_LABEL = {
    "drug_interactions": (
        "Concomitant use of warfarin may increase the anticoagulant effect of warfarin."
    ),
}

BOXED_WARNING_LABEL = {
    "boxed_warning": (
        "Concomitant use of warfarin and ibuprofen increases the risk of serious bleeding."
    ),
}


def _med(
    raw_name: str,
    *,
    generic_name: str | None = None,
    ingredients: list[str] | None = None,
) -> dict:
    med = {
        "status": "found",
        "raw_name": raw_name,
        "generic_name": generic_name,
        "related": {},
    }
    if ingredients:
        med["related"] = {"IN": ingredients}
    return med


def _warfarin_med(*, raw_name: str = "Warfarin 5 mg daily", generic_name: str = "warfarin"):
    return {
        "status": "found",
        "raw_name": raw_name,
        "generic_name": generic_name,
        "rxcui": "11289",
        "related": {"IN": ["warfarin"]},
    }


def _ibuprofen_med(*, raw_name: str = "Ibuprofen 400 mg TID", generic_name: str = "ibuprofen"):
    return {
        "status": "found",
        "raw_name": raw_name,
        "generic_name": generic_name,
        "rxcui": "5640",
        "related": {"IN": ["ibuprofen"]},
    }


def _label_map(*labels: tuple[str, dict]) -> dict[str, dict]:
    return dict(labels)


def _legacy_findings(medications: list[dict], labels: dict[str, dict] | None = None):
    with patch(
        "backend.services.clinical.interaction_detection.get_openfda_label_sections",
        side_effect=lambda ingredient: (labels or {}).get(ingredient, {}),
    ):
        report = detect_interactions(medications)
    return adapt_interaction_report(report), report


def _ci_findings(medications: list[dict], labels: dict[str, dict] | None = None):
    with patch(
        "backend.services.clinical.interaction_detection.get_openfda_label_sections",
        side_effect=lambda ingredient: (labels or {}).get(ingredient, {}),
    ):
        return evaluate_interaction_findings(medications=medications)


def _parity_signature(finding) -> tuple:
    return (
        finding.category,
        finding.severity,
        finding.rationale,
        finding.recommendation,
    )


def _report_entry_signature(entry: dict) -> tuple:
    return (
        entry.get("severity"),
        tuple(sorted(token.lower() for token in (entry.get("ingredients") or []))),
        entry.get("clinical_significance") or entry.get("summary"),
        entry.get("recommendation"),
    )


def assert_interaction_parity(*, medications: list[dict], labels: dict[str, dict] | None = None):
    legacy_findings, legacy_report = _legacy_findings(medications, labels)
    ci_findings, ci_report = _ci_findings(medications, labels)
    assert legacy_report["interaction_count"] == ci_report["interaction_count"]
    assert legacy_report["severity"] == ci_report["severity"]
    assert sorted(_parity_signature(f) for f in legacy_findings) == sorted(
        _parity_signature(f) for f in ci_findings
    )
    assert sorted(
        _report_entry_signature(entry) for entry in legacy_report.get("interactions") or []
    ) == sorted(
        _report_entry_signature(entry) for entry in ci_report.get("interactions") or []
    )
    for finding in ci_findings:
        assert finding.engine == "clinical_intelligence"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "interaction"


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_ingredient_pair_warfarin_ibuprofen(mock_labels):
    mock_labels.side_effect = lambda ingredient: _label_map(
        ("warfarin", WARFARIN_LABEL),
        ("ibuprofen", IBUPROFEN_LABEL),
    ).get(ingredient, {})
    medications = [_warfarin_med(), _ibuprofen_med()]
    assert_interaction_parity(medications=medications, labels=_label_map(
        ("warfarin", WARFARIN_LABEL),
        ("ibuprofen", IBUPROFEN_LABEL),
    ))
    findings, _ = _ci_findings(medications, _label_map(
        ("warfarin", WARFARIN_LABEL),
        ("ibuprofen", IBUPROFEN_LABEL),
    ))
    assert any(f.finding_id == "crit_warfarin_nsaid_bleeding" for f in findings)


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_brand_generic_normalization(mock_labels):
    labels = _label_map(("warfarin", WARFARIN_LABEL), ("ibuprofen", IBUPROFEN_LABEL))
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    medications = [
        _warfarin_med(raw_name="Coumadin 5 mg daily", generic_name="warfarin"),
        _ibuprofen_med(raw_name="Advil 400 mg", generic_name="ibuprofen"),
    ]
    assert_interaction_parity(medications=medications, labels=labels)


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_combination_product(mock_labels):
    labels = _label_map(
        ("warfarin", WARFARIN_LABEL),
        ("sulfamethoxazole", IBUPROFEN_LABEL),
        ("trimethoprim", IBUPROFEN_LABEL),
    )
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    medications = [
        _warfarin_med(),
        {
            "status": "found",
            "raw_name": "Bactrim DS",
            "generic_name": "sulfamethoxazole",
            "related": {"IN": ["sulfamethoxazole", "trimethoprim"]},
        },
    ]
    assert_interaction_parity(medications=medications, labels=labels)


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_duplicate_suppression_bidirectional(mock_labels):
    labels = _label_map(("warfarin", WARFARIN_LABEL), ("ibuprofen", IBUPROFEN_LABEL))
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    forward = [_warfarin_med(), _ibuprofen_med()]
    reverse = list(reversed(forward))
    assert_interaction_parity(medications=forward, labels=labels)
    assert_interaction_parity(medications=reverse, labels=labels)
    _, forward_report = _ci_findings(forward, labels)
    _, reverse_report = _ci_findings(reverse, labels)
    assert forward_report["interaction_count"] == 1
    assert reverse_report["interaction_count"] == 1


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_bidirectional_lookup(mock_labels):
    labels = _label_map(("warfarin", WARFARIN_LABEL), ("aspirin", ASPIRIN_LABEL))
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    medications = [
        _med("Aspirin 81 mg daily", generic_name="aspirin", ingredients=["aspirin"]),
        _med("Warfarin 5 mg daily", generic_name="warfarin", ingredients=["warfarin"]),
    ]
    assert_interaction_parity(medications=medications, labels=labels)


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_unknown_medication_skipped(mock_labels):
    mock_labels.return_value = {}
    medications = [
        _warfarin_med(),
        {"status": "not_found", "raw_name": "Unknown Drug X"},
    ]
    _, report = _ci_findings(medications, {})
    assert report["interaction_count"] == 0


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_missing_rxnorm_uses_raw_name(mock_labels):
    labels = _label_map(("warfarin", WARFARIN_LABEL), ("aspirin", ASPIRIN_LABEL))
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    medications = [
        {"status": "found", "raw_name": "Warfarin 5 mg daily"},
        {"status": "found", "raw_name": "Aspirin 81 mg daily"},
    ]
    assert_interaction_parity(medications=medications, labels=labels)


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_severity_mapping_boxed_warning(mock_labels):
    labels = _label_map(("warfarin", BOXED_WARNING_LABEL), ("ibuprofen", IBUPROFEN_LABEL))
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    findings, report = _ci_findings([_warfarin_med(), _ibuprofen_med()], labels)
    assert report["severity"] == "high"
    assert findings[0].severity == "high"


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_explanation_text(mock_labels):
    labels = _label_map(("warfarin", WARFARIN_LABEL), ("ibuprofen", IBUPROFEN_LABEL))
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    findings, _ = _ci_findings([_warfarin_med(), _ibuprofen_med()], labels)
    assert findings[0].extra.get("why")
    assert "Normalize medications" in (findings[0].extra.get("reasoning_steps") or [""])[0]


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_evidence_provenance(mock_labels):
    labels = _label_map(("warfarin", WARFARIN_LABEL), ("ibuprofen", IBUPROFEN_LABEL))
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    findings, report = _ci_findings([_warfarin_med(), _ibuprofen_med()], labels)
    assert findings[0].evidence
    assert report["interactions"][0].get("source") == "FDA DailyMed"


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_report_ordering_multiple_interactions(mock_labels):
    labels = _label_map(
        ("warfarin", WARFARIN_LABEL),
        ("aspirin", ASPIRIN_LABEL),
        ("simvastatin", SIMVASTATIN_LABEL),
    )
    mock_labels.side_effect = lambda ingredient: labels.get(ingredient, {})
    medications = [
        _warfarin_med(),
        _med("Aspirin 81 mg daily", generic_name="aspirin", ingredients=["aspirin"]),
        _med("Simvastatin 40 mg daily", generic_name="simvastatin", ingredients=["simvastatin"]),
    ]
    _, report = _ci_findings(medications, labels)
    assert report["interaction_count"] >= 2
    assert report["severity"] in {"high", "moderate", "low", "needs_review"}


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_negative_single_drug(mock_labels):
    mock_labels.return_value = WARFARIN_LABEL
    _, report = _ci_findings([_warfarin_med()], {"warfarin": WARFARIN_LABEL})
    assert report["interaction_count"] == 0
    assert report["severity"] == "none"


@patch("backend.services.clinical.interaction_detection.get_openfda_label_sections")
def test_ci_parity_negative_no_label_evidence(mock_labels):
    mock_labels.return_value = {}
    medications = [
        _med("Lisinopril 10 mg daily", generic_name="lisinopril", ingredients=["lisinopril"]),
        _med("Metformin 500 mg daily", generic_name="metformin", ingredients=["metformin"]),
    ]
    assert_interaction_parity(medications=medications, labels={})


def test_merge_replaces_legacy_interaction_findings():
    evidence = [Evidence(source="FDA DailyMed", source_type="label", reference_url="https://dailymed.nlm.nih.gov/")]
    legacy = Finding(
        category="interaction",
        severity="high",
        recommendation="Monitor INR",
        rationale="Bleeding risk",
        evidence=evidence,
        confidence="high",
        medication="Warfarin 5 mg daily",
        medications=["Warfarin 5 mg daily", "Ibuprofen 400 mg"],
        finding_id="legacy-interaction-1",
        engine="interactions",
        extra={"drug1": "Warfarin 5 mg daily", "drug2": "Ibuprofen 400 mg"},
    )
    ci = Finding(
        category="interaction",
        severity="high",
        recommendation="Monitor INR",
        rationale="Bleeding risk",
        evidence=evidence,
        confidence="high",
        medication="Warfarin 5 mg daily",
        medications=["Warfarin 5 mg daily", "Ibuprofen 400 mg"],
        finding_id="crit_warfarin_nsaid_bleeding",
        engine="clinical_intelligence",
        extra={
            "finding_family": "interaction",
            "producer": "clinical_intelligence",
            "drug1": "Warfarin 5 mg daily",
            "drug2": "Ibuprofen 400 mg",
        },
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        interaction_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].engine == "clinical_intelligence"
    assert is_interaction_family_finding(legacy)


def test_generator_does_not_import_legacy_interaction_producer():
    import importlib
    import subprocess
    from pathlib import Path

    import pytest

    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "detect_interactions" not in source
    assert "check_interactions" not in source
    assert "ci_result.interaction_report" in source

    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("backend.services.safety.interactions")

    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            r"check_interactions|backend\.services\.safety\.interactions",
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


def test_ci_family_imports_neutral_detection_only():
    source = inspect.getsource(
        __import__(
            "backend.services.intelligence.families.interactions",
            fromlist=["evaluate_interaction_findings"],
        )
    )
    assert "clinical.interaction_detection" in source
    assert "safety.interactions" not in source
