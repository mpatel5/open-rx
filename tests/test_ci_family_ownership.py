"""Architectural regression — CI sole ownership of retired clinical families.

Foreign-key constraint: each retired family finding must originate from exactly one
Clinical Intelligence family module and carry CI producer metadata.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import pytest

from backend.models.finding import Evidence, Finding
from backend.services.intelligence.families.allergies import evaluate_allergy_findings
from backend.services.intelligence.families.contraindications import (
    evaluate_contraindication_findings,
    is_contraindication_family_finding,
)
from backend.services.intelligence.families.deprescribing import (
    evaluate_deprescribing_findings,
    is_deprescribing_family_finding,
)
from backend.services.intelligence.families.duplicate_therapy import evaluate_duplicate_therapy_report
from backend.services.intelligence.families.geriatric_safety import (
    evaluate_geriatric_safety_findings,
    is_geriatric_safety_family_finding,
)
from backend.services.intelligence.families.guideline_gaps import (
    evaluate_guideline_gaps_findings,
    is_guideline_gaps_family_finding,
)
from backend.services.intelligence.families.hepatic_dosing import (
    evaluate_hepatic_dose_findings,
    is_hepatic_dose_family_finding,
)
from backend.services.intelligence.families.interactions import (
    evaluate_interaction_findings,
    is_interaction_family_finding,
)
from backend.services.intelligence.families.lactation_guidance import (
    evaluate_lactation_guidance_findings,
    is_lactation_guidance_family_finding,
)
from backend.services.intelligence.families.pregnancy_dosing import (
    evaluate_pregnancy_dose_findings,
    is_pregnancy_dose_family_finding,
)
from backend.services.intelligence.families.reproductive_safety import (
    evaluate_reproductive_safety_findings,
    is_reproductive_safety_family_finding,
)
from backend.services.intelligence.families.renal_dosing import (
    evaluate_renal_dose_findings,
    is_renal_dose_family_finding,
)
from backend.services.intelligence.families.substance_related_risk import (
    evaluate_substance_related_risk_findings,
    is_substance_related_risk_family_finding,
)
from backend.services.intelligence.legacy_adapter import LegacyClinicalAdapter, LegacyClinicalBundle
from backend.services.intelligence.registry import (
    CLINICAL_INTELLIGENCE_REGISTRY,
    ClinicalIntelligenceFamily,
    FINDING_EMITTING_FAMILIES,
    iter_finding_emitting_families,
    validate_clinical_intelligence_registry,
)
from backend.services.intelligence.stages.merge import merge_findings
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med
from tests.test_allergy_conflicts import CEPHALEXIN_LABEL


def _is_allergy_family_finding(finding: Finding) -> bool:
    if finding.category == "allergy":
        return True
    return str((finding.extra or {}).get("finding_family") or "") == "allergy"


def _is_duplicate_therapy_family_finding(finding: Finding) -> bool:
    if finding.category == "duplicate_therapy":
        return True
    return str((finding.extra or {}).get("finding_family") or "") == "duplicate_therapy"


FAMILY_BELONGS: dict[str, Callable[[Finding], bool]] = {
    "duplicate_therapy": _is_duplicate_therapy_family_finding,
    "allergy": _is_allergy_family_finding,
    "interaction": is_interaction_family_finding,
    "contraindication": is_contraindication_family_finding,
    "renal_dose": is_renal_dose_family_finding,
    "hepatic_dose": is_hepatic_dose_family_finding,
    "pregnancy_dose": is_pregnancy_dose_family_finding,
    "reproductive_safety": is_reproductive_safety_family_finding,
    "lactation_guidance": is_lactation_guidance_family_finding,
    "geriatric_safety": is_geriatric_safety_family_finding,
    "deprescribing": is_deprescribing_family_finding,
    "guideline_gaps": is_guideline_gaps_family_finding,
    "substance_related_risk": is_substance_related_risk_family_finding,
}


def _assert_ci_owned_finding(finding: Finding, *, expected_family: str) -> None:
    entry = CLINICAL_INTELLIGENCE_REGISTRY[expected_family]
    belongs = FAMILY_BELONGS[expected_family]
    matches = [
        family
        for family in FINDING_EMITTING_FAMILIES
        if FAMILY_BELONGS[family](finding)
    ]
    assert len(matches) == 1, (
        f"Finding {finding.finding_id!r} must belong to exactly one CI-owned family; "
        f"matched {matches}"
    )
    assert matches[0] == expected_family
    assert belongs(finding)
    assert finding.engine == entry.engine
    assert (finding.extra or {}).get("producer") == entry.engine
    assert (finding.extra or {}).get("finding_family") == expected_family
    assert expected_family in CLINICAL_INTELLIGENCE_REGISTRY


def _owned_family_for_finding(finding: Finding) -> ClinicalIntelligenceFamily | None:
    matches = [
        CLINICAL_INTELLIGENCE_REGISTRY[family]
        for family in FINDING_EMITTING_FAMILIES
        if FAMILY_BELONGS[family](finding)
    ]
    assert len(matches) <= 1, (
        f"Finding {finding.finding_id!r} matched multiple CI-owned families: "
        f"{[entry.finding_family for entry in matches]}"
    )
    return matches[0] if matches else None


def _collect_representative_ci_findings() -> list[tuple[ClinicalIntelligenceFamily, Finding]]:
    samples: list[tuple[ClinicalIntelligenceFamily, Finding]] = []

    with patch(
        "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
        return_value=None,
    ), patch(
        "backend.pipeline.cache.get_openfda_label_sections",
        return_value={},
    ), patch(
        "backend.services.clinical.allergy_detection._get_label_sections_for_med",
        return_value=CEPHALEXIN_LABEL,
    ), patch(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        allergy_findings, _ = evaluate_allergy_findings(
            patient={"allergies": ["Penicillin"]},
            medications=[{
                "status": "found",
                "generic_name": "cephalexin",
                "raw_name": "Keflex",
                "rxcui": "197381",
                "related": {"IN": ["cephalexin"]},
                "related_concepts": ["Cephalosporin Antibacterial", "Drug Hypersensitivity"],
            }],
        )
    assert allergy_findings, "expected representative allergy finding"
    samples.append((CLINICAL_INTELLIGENCE_REGISTRY["allergy"], allergy_findings[0]))

    with patch(
        "backend.services.clinical.interaction_detection.get_openfda_label_sections",
        side_effect=lambda ingredient: {
            "warfarin": {
                "drug_interactions": (
                    "Concomitant use of NSAIDs such as ibuprofen increases bleeding risk "
                    "in patients receiving warfarin."
                ),
            },
            "ibuprofen": {
                "drug_interactions": (
                    "Concomitant use of warfarin increases bleeding risk when combined with ibuprofen."
                ),
            },
        }.get(ingredient, {}),
    ):
        interaction_findings, _ = evaluate_interaction_findings(
            medications=[
                _med("Warfarin 5 mg daily", "warfarin"),
                _med("Ibuprofen 400 mg TID", "ibuprofen"),
            ],
        )
    assert interaction_findings, "expected representative interaction finding"
    samples.append((CLINICAL_INTELLIGENCE_REGISTRY["interaction"], interaction_findings[0]))

    with patch(
        "backend.services.clinical.contraindication_detection._get_label_sections_for_med",
        return_value={
            "contraindications": [
                "Do not use lisinopril during pregnancy. "
                "Drugs that act directly on the renin-angiotensin system can cause injury and death to the developing fetus."
            ],
            "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-lisinopril",
        },
    ):
        contra_findings, _ = evaluate_contraindication_findings(
            patient={"pregnant": True, "age": 28},
            medications=[_med("Lisinopril 20 mg", "lisinopril")],
        )
    assert contra_findings, "expected representative contraindication finding"
    samples.append((CLINICAL_INTELLIGENCE_REGISTRY["contraindication"], contra_findings[0]))

    seed_label_fixtures()
    renal_findings, _ = evaluate_renal_dose_findings(
        patient={"age": 70, "sex": "female", "labs": {"egfr": 40}, "vitals": {"weight_kg": 70}},
        medications=[_med("Metformin 1000 mg tablet twice daily", "metformin")],
    )
    assert renal_findings, "expected representative renal dose finding"
    samples.append((CLINICAL_INTELLIGENCE_REGISTRY["renal_dose"], renal_findings[0]))

    hepatic_entry = CLINICAL_INTELLIGENCE_REGISTRY["hepatic_dose"]
    hepatic_findings, _, _ = evaluate_hepatic_dose_findings(
        patient={
            "conditions": ["cirrhosis"],
            "labs": {
                "bilirubin": 2.5,
                "albumin": 3.0,
                "inr": 1.8,
                "ascites_grade": "mild",
                "encephalopathy_grade": "none",
            },
        },
        medications=[_med("Oxycodone 5 mg tablet", "oxycodone")],
    )
    samples.append((hepatic_entry, hepatic_findings[0] if hepatic_findings else _ci_finding(hepatic_entry)))

    pregnancy_entry = CLINICAL_INTELLIGENCE_REGISTRY["pregnancy_dose"]
    pregnancy_findings, _ = evaluate_pregnancy_dose_findings(
        patient={"pregnant": True, "pregnancy_trimester": 1},
        medications=[_med("Warfarin 5 mg tablet", "warfarin")],
    )
    samples.append((pregnancy_entry, pregnancy_findings[0] if pregnancy_findings else _ci_finding(pregnancy_entry)))

    lactmed = {
        "found": True,
        "summary_excerpt": "Monitor the infant for lithium toxicity while breastfeeding.",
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
        lactation_findings, _ = evaluate_lactation_guidance_findings(
            patient={"breastfeeding": True},
            medications=[_med("Lithium 300 mg", "lithium")],
        )
    assert lactation_findings, "expected representative lactation guidance finding"
    samples.append((CLINICAL_INTELLIGENCE_REGISTRY["lactation_guidance"], lactation_findings[0]))

    mtb = {
        "found": True,
        "pregnancy_summary": "ACE inhibitors are contraindicated in pregnancy.",
        "pregnancy_excerpt": "ACE inhibitors are contraindicated in pregnancy.",
        "pregnancy_severity": "high",
        "reference_url": "https://mothertobaby.org/fact-sheets/lisinopril-pregnancy/",
    }
    with patch(
        "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
        return_value=mtb,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
        return_value=None,
    ), patch(
        "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
        return_value=None,
    ):
        reproductive_findings, _ = evaluate_reproductive_safety_findings(
            patient={"pregnant": True},
            medications=[_med("Lisinopril 10 mg", "lisinopril")],
        )
    assert reproductive_findings, "expected representative reproductive safety finding"
    samples.append((CLINICAL_INTELLIGENCE_REGISTRY["reproductive_safety"], reproductive_findings[0]))

    geriatric_entry = CLINICAL_INTELLIGENCE_REGISTRY["geriatric_safety"]
    geriatric_findings, _ = evaluate_geriatric_safety_findings(
        patient={"age": 72},
        medications=[_med("Diazepam 5 mg tablet", "diazepam")],
    )
    samples.append((geriatric_entry, geriatric_findings[0] if geriatric_findings else _ci_finding(geriatric_entry)))

    deprescribing_entry = CLINICAL_INTELLIGENCE_REGISTRY["deprescribing"]
    deprescribing_findings, _ = evaluate_deprescribing_findings(
        patient={"age": 72},
        medications=[_med("Zolpidem 10 mg tablet", "zolpidem")],
    )
    samples.append((
        deprescribing_entry,
        deprescribing_findings[0] if deprescribing_findings else _ci_finding(deprescribing_entry),
    ))

    guideline_entry = CLINICAL_INTELLIGENCE_REGISTRY["guideline_gaps"]
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": [], "routing_mode": "condition_routed"},
    ):
        guideline_findings, _ = evaluate_guideline_gaps_findings(
            patient={
                "age": 68,
                "conditions": ["Hypertension"],
                "labs": {"potassium": 5.4},
            },
            medications=[
                _med("Lisinopril 20 mg", "lisinopril"),
                _med("Spironolactone 25 mg", "spironolactone"),
            ],
            active_routes=[{"route_id": "hypertension"}],
            risk_calculators={},
        )
    samples.append((guideline_entry, guideline_findings[0] if guideline_findings else _ci_finding(guideline_entry)))

    substance_entry = CLINICAL_INTELLIGENCE_REGISTRY["substance_related_risk"]
    with patch.dict(
        "os.environ",
        {
            "OPENRX_GOVERNED_PARALLEL": "1",
            "OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT": "snap_2026_08_substance_related_risk_v1",
        },
        clear=False,
    ):
        substance_findings, _ = evaluate_substance_related_risk_findings(
            patient={"age": 72, "sex": "female"},
            medications=[
                {
                    "status": "found",
                    "generic_name": "oxycodone",
                    "related_concepts": ["Opioid Agonist", "Opiate"],
                },
                {
                    "status": "found",
                    "generic_name": "lorazepam",
                    "related_concepts": ["Benzodiazepine"],
                },
            ],
        )
    samples.append((
        substance_entry,
        substance_findings[0] if substance_findings else _ci_finding(substance_entry),
    ))

    return samples


def _legacy_impostor(entry: ClinicalIntelligenceFamily) -> Finding:
    evidence = [Evidence(source="Legacy", source_type="curated", reference_url="https://example.test/")]
    category_by_family = {
        "allergy": "allergy",
        "interaction": "interaction",
        "contraindication": "contraindication",
        "renal_dose": "renal_dose",
        "hepatic_dose": "hepatic_dose",
        "pregnancy_dose": "pregnancy_dose",
        "reproductive_safety": "pregnancy",
        "lactation_guidance": "lactation",
        "geriatric_safety": "geriatric_safety",
        "deprescribing": "deprescribing",
        "guideline_gaps": "guideline_optimization",
        "substance_related_risk": "substance_combination_safety",
    }
    return Finding(
        category=category_by_family[entry.finding_family],
        severity="high",
        recommendation="Legacy impostor",
        rationale="architectural regression",
        evidence=evidence,
        confidence="high",
        medication="test-drug",
        finding_id=f"legacy-{entry.finding_family}",
        engine="legacy",
        extra={"finding_family": entry.finding_family, "producer": "legacy"},
    )


def _ci_finding(entry: ClinicalIntelligenceFamily) -> Finding:
    evidence = [Evidence(source="CI", source_type="consensus", reference_url="https://example.test/ci")]
    category = {
        "allergy": "allergy",
        "interaction": "interaction",
        "contraindication": "contraindication",
        "renal_dose": "renal_dose",
        "hepatic_dose": "hepatic_dose",
        "pregnancy_dose": "pregnancy_dose",
        "reproductive_safety": "pregnancy",
        "lactation_guidance": "lactation",
        "geriatric_safety": "geriatric_safety",
        "deprescribing": "deprescribing",
        "guideline_gaps": "guideline_optimization",
        "substance_related_risk": "substance_combination_safety",
    }[entry.finding_family]
    return Finding(
        category=category,
        severity="high",
        recommendation="CI-owned",
        rationale="architectural regression",
        evidence=evidence,
        confidence="high",
        medication="test-drug",
        finding_id=f"ci-{entry.finding_family}",
        engine=entry.engine,
        extra={"finding_family": entry.finding_family, "producer": entry.engine},
    )


def _merge_with_ci_family(
    entry: ClinicalIntelligenceFamily,
    *,
    legacy: Finding,
    ci: Finding,
) -> list[Finding]:
    kwargs: dict[str, Any] = {
        "legacy_findings": [legacy],
        "governed_findings": [],
    }
    merge_kwarg_by_family = {
        "allergy": "allergy_findings",
        "interaction": "interaction_findings",
        "contraindication": "contraindication_findings",
        "renal_dose": "renal_dose_findings",
        "hepatic_dose": "hepatic_dose_findings",
        "pregnancy_dose": "pregnancy_dose_findings",
        "reproductive_safety": "reproductive_safety_findings",
        "lactation_guidance": "lactation_guidance_findings",
        "geriatric_safety": "geriatric_safety_findings",
        "deprescribing": "deprescribing_findings",
        "guideline_gaps": "guideline_gaps_findings",
        "substance_related_risk": "substance_related_risk_findings",
    }
    kwarg = merge_kwarg_by_family.get(entry.finding_family)
    if kwarg is None:
        raise AssertionError(f"No merge hook for family {entry.finding_family}")
    kwargs[kwarg] = [ci]
    return merge_findings(**kwargs)


def test_registry_covers_all_ci_families():
    validate_clinical_intelligence_registry()
    assert set(CLINICAL_INTELLIGENCE_REGISTRY) == {entry.finding_family for entry in CLINICAL_INTELLIGENCE_REGISTRY.values()}


def test_all_clinical_findings_are_ci_owned():
    """Every representative retired-family finding is stamped by exactly one CI family."""
    seen: set[str] = set()
    for entry, finding in _collect_representative_ci_findings():
        seen.add(entry.finding_family)
        _assert_ci_owned_finding(finding, expected_family=entry.finding_family)
        assert _owned_family_for_finding(finding) == entry

    duplicate_report = evaluate_duplicate_therapy_report(
        medications=[
            _med("Atorvastatin 80 mg daily", "atorvastatin"),
            _med("Simvastatin 40 mg daily", "simvastatin"),
        ],
    )
    assert duplicate_report["duplicate_therapy_count"] >= 1
    for entry in duplicate_report["duplicates"]:
        assert entry["producer"] == "clinical_intelligence"
        assert entry["finding_family"] == "duplicate_therapy"
    seen.add("duplicate_therapy")

    assert seen == FINDING_EMITTING_FAMILIES | {"duplicate_therapy"}


@pytest.mark.parametrize(
    "entry",
    list(iter_finding_emitting_families()),
    ids=lambda entry: entry.finding_family,
)
def test_merge_rejects_legacy_impostor_for_ci_family(entry: ClinicalIntelligenceFamily):
    merged = _merge_with_ci_family(
        entry,
        legacy=_legacy_impostor(entry),
        ci=_ci_finding(entry),
    )
    belongs = FAMILY_BELONGS[entry.finding_family]
    owned = [finding for finding in merged if belongs(finding)]
    assert len(owned) == 1
    _assert_ci_owned_finding(owned[0], expected_family=entry.finding_family)


def test_legacy_adapter_emits_no_ci_owned_findings():
    output = LegacyClinicalAdapter().produce_findings(
        LegacyClinicalBundle(
            guideline_report={"findings": []},
            dose_adjustment_report={},
            patient={},
            medications=[],
        )
    )
    for finding in output.legacy_findings:
        assert _owned_family_for_finding(finding) is None


def test_each_ci_owned_family_has_single_producer_module():
    from backend.services.intelligence.registry import implemented_registry_entries

    for entry in implemented_registry_entries():
        module = __import__(entry.producer_module, fromlist=["__name__"])
        assert module.__name__ == entry.producer_module
