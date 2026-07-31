"""Tests for neutral deprescribing context and synthesis layers."""

from __future__ import annotations

import importlib
import inspect

import pytest

from backend.models.finding import Evidence, Finding
from backend.services.clinical.deprescribing_context import (
    DeprescribingContext,
    build_deprescribing_context,
    findings_by_medication,
    findings_for_family,
)
from backend.services.clinical.deprescribing_synthesis import (
    DeprescribingCandidate,
    synthesize_deprescribing_candidates,
)
from tests.med_fixtures import test_med as _med

_FORBIDDEN_IMPORT_MARKERS = (
    "intelligence.families",
    "clinical.geriatric_detection",
    "clinical.interaction_detection",
    "clinical.duplicate_therapy_detection",
    "clinical.contraindication_detection",
    "clinical.renal_dosing_detection",
    "clinical.hepatic_dosing_detection",
    "clinical.pregnancy_dosing_detection",
    "clinical.reproductive_safety_detection",
    "clinical.lactation_detection",
    "optimization.deprescribing",
)


def _evidence() -> list[Evidence]:
    return [
        Evidence(
            source="DailyMed",
            source_type="label",
            reference_url="https://dailymed.nlm.nih.gov/",
            citation="test",
        )
    ]


def _upstream_finding(
    *,
    finding_family: str,
    finding_id: str,
    medications: list[str],
    severity: str = "moderate",
    action: str | None = None,
) -> Finding:
    category = finding_family
    if finding_family == "lactation_guidance":
        category = "lactation"
    if finding_family == "pregnancy_dose":
        category = "pregnancy"
    extra = {
        "finding_family": finding_family,
        "producer": "clinical_intelligence",
    }
    if action is not None:
        extra["action"] = action
    return Finding(
        category=category,
        severity=severity,
        recommendation="Review medication",
        rationale="Upstream CI finding",
        confidence="moderate",
        finding_id=finding_id,
        medications=medications,
        evidence=_evidence(),
        extra=extra,
    )


def _context(
    *,
    medications: list[dict] | None = None,
    findings: list[Finding] | None = None,
    patient: dict | None = None,
) -> DeprescribingContext:
    return build_deprescribing_context(
        medications=medications,
        findings=findings,
        patient=patient,
    )


def test_groups_multiple_findings_for_same_medication():
    findings = [
        _upstream_finding(
            finding_family="geriatric_safety",
            finding_id="geriatric_zolpidem",
            medications=["Zolpidem 5 mg"],
            severity="high",
        ),
        _upstream_finding(
            finding_family="interaction",
            finding_id="interaction_zolpidem",
            medications=["Zolpidem 5 mg"],
            severity="moderate",
        ),
    ]
    context = _context(
        medications=[_med("Zolpidem 5 mg nightly", "zolpidem")],
        findings=findings,
        patient={"age": 82},
    )

    grouped = findings_by_medication(context)
    zolpidem_key = next(iter(grouped))
    assert len(grouped[zolpidem_key]) == 2

    result = synthesize_deprescribing_candidates(context)
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert set(candidate.supporting_finding_ids) == {"geriatric_zolpidem", "interaction_zolpidem"}


def test_preserves_supporting_finding_ids_and_families():
    findings = [
        _upstream_finding(
            finding_family="renal_dose",
            finding_id="renal_metformin",
            medications=["Metformin 500 mg"],
        ),
        _upstream_finding(
            finding_family="hepatic_dose",
            finding_id="hepatic_metformin",
            medications=["Metformin 500 mg"],
        ),
    ]
    context = _context(
        medications=[_med("Metformin 500 mg BID", "metformin")],
        findings=findings,
    )
    candidate = synthesize_deprescribing_candidates(context).candidates[0]
    assert candidate.supporting_finding_ids == ("hepatic_metformin", "renal_metformin")
    assert candidate.supporting_families == ("hepatic_dose", "renal_dose")


def test_ignores_unsupported_families():
    findings = [
        _upstream_finding(
            finding_family="geriatric_safety",
            finding_id="geriatric_diazepam",
            medications=["Diazepam 5 mg"],
        ),
        _upstream_finding(
            finding_family="allergy",
            finding_id="allergy_penicillin",
            medications=["Penicillin VK"],
        ),
    ]
    context = _context(
        medications=[_med("Diazepam 5 mg", "diazepam")],
        findings=findings,
    )

    assert findings_for_family(context, "allergy") == ()
    result = synthesize_deprescribing_candidates(context)
    assert result.diagnostics.unsupported_finding_count == 1
    assert "allergy" in result.diagnostics.ignored_families
    assert result.diagnostics.ignored_finding_ids == ("allergy_penicillin",)
    assert len(result.candidates) == 1
    assert result.candidates[0].supporting_families == ("geriatric_safety",)


def test_deduplicates_duplicate_finding_references():
    finding = _upstream_finding(
        finding_family="interaction",
        finding_id="interaction_warfarin",
        medications=["Warfarin 5 mg"],
    )
    context = _context(
        medications=[_med("Warfarin 5 mg daily", "warfarin")],
        findings=[finding, finding],
    )
    candidate = synthesize_deprescribing_candidates(context).candidates[0]
    assert candidate.supporting_finding_ids == ("interaction_warfarin",)


def test_ranks_stronger_multi_signal_candidates_above_single_signal():
    multi = _context(
        medications=[
            _med("Zolpidem 5 mg nightly", "zolpidem"),
            _med("Diazepam 5 mg", "diazepam"),
        ],
        findings=[
            _upstream_finding(
                finding_family="geriatric_safety",
                finding_id="geriatric_zolpidem",
                medications=["Zolpidem 5 mg"],
                severity="high",
            ),
            _upstream_finding(
                finding_family="interaction",
                finding_id="interaction_zolpidem",
                medications=["Zolpidem 5 mg"],
                severity="high",
            ),
            _upstream_finding(
                finding_family="renal_dose",
                finding_id="renal_diazepam",
                medications=["Diazepam 5 mg"],
                severity="moderate",
            ),
        ],
        patient={"age": 84},
    )
    ranked = synthesize_deprescribing_candidates(multi).candidates
    assert len(ranked) == 2
    assert ranked[0].priority_score > ranked[1].priority_score
    assert len(ranked[0].supporting_finding_ids) > len(ranked[1].supporting_finding_ids)


def test_produces_stable_ordering_on_ties():
    findings = [
        _upstream_finding(
            finding_family="interaction",
            finding_id="interaction_a",
            medications=["Atorvastatin 20 mg"],
            severity="moderate",
        ),
        _upstream_finding(
            finding_family="interaction",
            finding_id="interaction_b",
            medications=["Simvastatin 20 mg"],
            severity="moderate",
        ),
    ]
    context = _context(
        medications=[
            _med("Atorvastatin 20 mg", "atorvastatin"),
            _med("Simvastatin 20 mg", "simvastatin"),
        ],
        findings=findings,
    )
    first = synthesize_deprescribing_candidates(context).candidates
    second = synthesize_deprescribing_candidates(context).candidates
    assert [candidate.medication_key for candidate in first] == [
        candidate.medication_key for candidate in second
    ]


def test_emits_no_finding_objects():
    context = _context(
        medications=[_med("Zolpidem 5 mg nightly", "zolpidem")],
        findings=[
            _upstream_finding(
                finding_family="geriatric_safety",
                finding_id="geriatric_zolpidem",
                medications=["Zolpidem 5 mg"],
            )
        ],
    )
    result = synthesize_deprescribing_candidates(context)
    assert isinstance(result.candidates[0], DeprescribingCandidate)
    assert not any(isinstance(value, Finding) for value in result.candidates)


def test_deprescribing_candidate_reasons_only_from_upstream_findings():
    context = _context(
        medications=[_med("Zolpidem 5 mg nightly", "zolpidem")],
        findings=[],
        patient={"age": 82, "goals": ["avoid falls"]},
    )
    result = synthesize_deprescribing_candidates(context)
    assert result.candidates == ()
    assert result.diagnostics.unsupported_finding_count == 0


@pytest.mark.parametrize("module_name", [
    "backend.services.clinical.deprescribing_context",
    "backend.services.clinical.deprescribing_synthesis",
])
def test_deprescribing_synthesis_respects_import_boundary(module_name: str):
    module = importlib.import_module(module_name)
    source = inspect.getsource(module)
    for marker in _FORBIDDEN_IMPORT_MARKERS:
        assert marker not in source, f"{module_name} must not import {marker}"


def test_deprescribing_synthesis_does_not_call_legacy_producer():
    source = inspect.getsource(
        importlib.import_module("backend.services.clinical.deprescribing_synthesis")
    )
    assert "build_deprescribing_report" not in source
    assert "evaluate_deprescribing_rules" not in source
    assert "load_deprescribing_rules_catalog" not in source
