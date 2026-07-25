"""Architectural regression — CI sole ownership of retired clinical families.

Foreign-key constraint: each retired family finding must originate from exactly one
Clinical Intelligence family module and carry CI producer metadata.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from unittest.mock import patch

import pytest

from backend.models.finding import Evidence, Finding
from backend.services.intelligence.families.allergies import evaluate_allergy_findings
from backend.services.intelligence.families.contraindications import (
    evaluate_contraindication_findings,
    is_contraindication_family_finding,
)
from backend.services.intelligence.families.duplicate_therapy import evaluate_duplicate_therapy_report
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
from backend.services.intelligence.families.geriatric_safety import (
    evaluate_geriatric_safety_findings,
    is_geriatric_safety_family_finding,
)
from backend.services.intelligence.families.reproductive_safety import (
    evaluate_reproductive_safety_findings,
    is_reproductive_safety_family_finding,
)
from backend.services.intelligence.families.renal_dosing import (
    evaluate_renal_dose_findings,
    is_renal_dose_family_finding,
)
from backend.services.intelligence.legacy_adapter import LegacyClinicalAdapter, LegacyClinicalBundle
from backend.services.intelligence.stages.merge import merge_findings
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med
from tests.test_allergy_conflicts import CEPHALEXIN_LABEL


@dataclass(frozen=True)
class CiOwnedFamily:
    name: str
    finding_family: str
    belongs: Callable[[Finding], bool]
    sole_producer: str
    emits_findings: bool = True


def _is_allergy_family_finding(finding: Finding) -> bool:
    if finding.category == "allergy":
        return True
    return str((finding.extra or {}).get("finding_family") or "") == "allergy"


def _is_duplicate_therapy_family_finding(finding: Finding) -> bool:
    if finding.category == "duplicate_therapy":
        return True
    return str((finding.extra or {}).get("finding_family") or "") == "duplicate_therapy"


CI_OWNED_FAMILIES: tuple[CiOwnedFamily, ...] = (
    CiOwnedFamily(
        name="duplicate therapy",
        finding_family="duplicate_therapy",
        belongs=_is_duplicate_therapy_family_finding,
        sole_producer="backend.services.intelligence.families.duplicate_therapy",
        emits_findings=False,
    ),
    CiOwnedFamily(
        name="allergy",
        finding_family="allergy",
        belongs=_is_allergy_family_finding,
        sole_producer="backend.services.intelligence.families.allergies",
    ),
    CiOwnedFamily(
        name="interaction",
        finding_family="interaction",
        belongs=is_interaction_family_finding,
        sole_producer="backend.services.intelligence.families.interactions",
    ),
    CiOwnedFamily(
        name="contraindication",
        finding_family="contraindication",
        belongs=is_contraindication_family_finding,
        sole_producer="backend.services.intelligence.families.contraindications",
    ),
    CiOwnedFamily(
        name="renal dosing",
        finding_family="renal_dose",
        belongs=is_renal_dose_family_finding,
        sole_producer="backend.services.intelligence.families.renal_dosing",
    ),
    CiOwnedFamily(
        name="hepatic dosing",
        finding_family="hepatic_dose",
        belongs=is_hepatic_dose_family_finding,
        sole_producer="backend.services.intelligence.families.hepatic_dosing",
    ),
    CiOwnedFamily(
        name="pregnancy dosing",
        finding_family="pregnancy_dose",
        belongs=is_pregnancy_dose_family_finding,
        sole_producer="backend.services.intelligence.families.pregnancy_dosing",
    ),
    CiOwnedFamily(
        name="reproductive safety",
        finding_family="reproductive_safety",
        belongs=is_reproductive_safety_family_finding,
        sole_producer="backend.services.intelligence.families.reproductive_safety",
    ),
    CiOwnedFamily(
        name="lactation guidance",
        finding_family="lactation_guidance",
        belongs=is_lactation_guidance_family_finding,
        sole_producer="backend.services.intelligence.families.lactation_guidance",
    ),
    CiOwnedFamily(
        name="geriatric safety",
        finding_family="geriatric_safety",
        belongs=is_geriatric_safety_family_finding,
        sole_producer="backend.services.intelligence.families.geriatric_safety",
    ),
)


def _assert_ci_owned_finding(finding: Finding, *, expected_family: str) -> None:
    matches = [entry for entry in CI_OWNED_FAMILIES if entry.belongs(finding)]
    assert len(matches) == 1, (
        f"Finding {finding.finding_id!r} must belong to exactly one CI-owned family; "
        f"matched {[entry.name for entry in matches]}"
    )
    assert matches[0].finding_family == expected_family
    assert finding.engine == "clinical_intelligence"
    assert (finding.extra or {}).get("producer") == "clinical_intelligence"
    assert (finding.extra or {}).get("finding_family") == expected_family


def _owned_family_for_finding(finding: Finding) -> CiOwnedFamily | None:
    matches = [entry for entry in CI_OWNED_FAMILIES if entry.emits_findings and entry.belongs(finding)]
    assert len(matches) <= 1, (
        f"Finding {finding.finding_id!r} matched multiple CI-owned families: "
        f"{[entry.name for entry in matches]}"
    )
    return matches[0] if matches else None


def _collect_representative_ci_findings() -> list[tuple[CiOwnedFamily, Finding]]:
    samples: list[tuple[CiOwnedFamily, Finding]] = []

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
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "allergy"),
        allergy_findings[0],
    ))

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
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "interaction"),
        interaction_findings[0],
    ))

    contra_findings, _ = evaluate_contraindication_findings(
        patient={"pregnant": True, "age": 28},
        medications=[_med("Lisinopril 20 mg", "lisinopril")],
    )
    assert contra_findings, "expected representative contraindication finding"
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "contraindication"),
        contra_findings[0],
    ))

    seed_label_fixtures()
    renal_findings, _ = evaluate_renal_dose_findings(
        patient={"age": 70, "sex": "female", "labs": {"egfr": 40}, "vitals": {"weight_kg": 70}},
        medications=[_med("Metformin 1000 mg tablet twice daily", "metformin")],
    )
    assert renal_findings, "expected representative renal dose finding"
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "renal_dose"),
        renal_findings[0],
    ))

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
    assert hepatic_findings, "expected representative hepatic dose finding"
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "hepatic_dose"),
        hepatic_findings[0],
    ))

    pregnancy_findings, _ = evaluate_pregnancy_dose_findings(
        patient={"pregnant": True, "pregnancy_trimester": 1},
        medications=[_med("Warfarin 5 mg tablet", "warfarin")],
    )
    assert pregnancy_findings, "expected representative pregnancy dose finding"
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "pregnancy_dose"),
        pregnancy_findings[0],
    ))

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
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "lactation_guidance"),
        lactation_findings[0],
    ))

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
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "reproductive_safety"),
        reproductive_findings[0],
    ))

    geriatric_findings, _ = evaluate_geriatric_safety_findings(
        patient={"age": 72},
        medications=[_med("Diazepam 5 mg tablet", "diazepam")],
    )
    assert geriatric_findings, "expected representative geriatric safety finding"
    samples.append((
        next(entry for entry in CI_OWNED_FAMILIES if entry.finding_family == "geriatric_safety"),
        geriatric_findings[0],
    ))

    return samples


def _legacy_impostor(family: CiOwnedFamily) -> Finding:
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
    }
    return Finding(
        category=category_by_family[family.finding_family],
        severity="high",
        recommendation="Legacy impostor",
        rationale="architectural regression",
        evidence=evidence,
        confidence="high",
        medication="test-drug",
        finding_id=f"legacy-{family.finding_family}",
        engine="legacy",
        extra={"finding_family": family.finding_family, "producer": "legacy"},
    )


def _ci_finding(family: CiOwnedFamily) -> Finding:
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
    }[family.finding_family]
    return Finding(
        category=category,
        severity="high",
        recommendation="CI-owned",
        rationale="architectural regression",
        evidence=evidence,
        confidence="high",
        medication="test-drug",
        finding_id=f"ci-{family.finding_family}",
        engine="clinical_intelligence",
        extra={"finding_family": family.finding_family, "producer": "clinical_intelligence"},
    )


def _merge_with_ci_family(
    family: CiOwnedFamily,
    *,
    legacy: Finding,
    ci: Finding,
) -> list[Finding]:
    kwargs: dict[str, Any] = {
        "legacy_findings": [legacy],
        "governed_findings": [],
    }
    if family.finding_family == "allergy":
        kwargs["allergy_findings"] = [ci]
    elif family.finding_family == "interaction":
        kwargs["interaction_findings"] = [ci]
    elif family.finding_family == "contraindication":
        kwargs["contraindication_findings"] = [ci]
    elif family.finding_family == "renal_dose":
        kwargs["renal_dose_findings"] = [ci]
    elif family.finding_family == "hepatic_dose":
        kwargs["hepatic_dose_findings"] = [ci]
    elif family.finding_family == "pregnancy_dose":
        kwargs["pregnancy_dose_findings"] = [ci]
    elif family.finding_family == "reproductive_safety":
        kwargs["reproductive_safety_findings"] = [ci]
    elif family.finding_family == "lactation_guidance":
        kwargs["lactation_guidance_findings"] = [ci]
    elif family.finding_family == "geriatric_safety":
        kwargs["geriatric_safety_findings"] = [ci]
    else:
        raise AssertionError(f"No merge hook for family {family.name}")
    return merge_findings(**kwargs)


def test_ci_owned_registry_covers_ten_families():
    assert len(CI_OWNED_FAMILIES) == 10
    assert {entry.finding_family for entry in CI_OWNED_FAMILIES} == {
        "duplicate_therapy",
        "allergy",
        "interaction",
        "contraindication",
        "renal_dose",
        "hepatic_dose",
        "pregnancy_dose",
        "reproductive_safety",
        "lactation_guidance",
        "geriatric_safety",
    }


def test_all_clinical_findings_are_ci_owned():
    """Every representative retired-family finding is stamped by exactly one CI family."""
    seen: set[str] = set()
    for family, finding in _collect_representative_ci_findings():
        seen.add(family.finding_family)
        _assert_ci_owned_finding(finding, expected_family=family.finding_family)
        assert _owned_family_for_finding(finding) is family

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

    assert seen == {entry.finding_family for entry in CI_OWNED_FAMILIES}


@pytest.mark.parametrize(
    "family",
    [entry for entry in CI_OWNED_FAMILIES if entry.emits_findings],
    ids=lambda entry: entry.finding_family,
)
def test_merge_rejects_legacy_impostor_for_ci_family(family: CiOwnedFamily):
    merged = _merge_with_ci_family(
        family,
        legacy=_legacy_impostor(family),
        ci=_ci_finding(family),
    )
    owned = [finding for finding in merged if family.belongs(finding)]
    assert len(owned) == 1
    _assert_ci_owned_finding(owned[0], expected_family=family.finding_family)


def test_legacy_adapter_emits_no_ci_owned_findings():
    output = LegacyClinicalAdapter().produce_findings(
        LegacyClinicalBundle(
            deprescribing_report={"findings": []},
            guideline_report={"findings": []},
            dose_adjustment_report={},
            patient={},
            medications=[],
        )
    )
    for finding in output.legacy_findings:
        assert _owned_family_for_finding(finding) is None


def test_each_ci_owned_family_has_single_producer_module():
    for family in CI_OWNED_FAMILIES:
        module = __import__(family.sole_producer, fromlist=["__name__"])
        assert module.__name__ == family.sole_producer
