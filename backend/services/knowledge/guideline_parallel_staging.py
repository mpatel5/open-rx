"""Parallel staging validation for the AF oral anticoagulation guideline slice."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.findings.adapters import adapt_guideline_gap_report
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.guideline_parity import AF_ANTICOAGULATION_GAP_RULE_ID
from backend.services.knowledge.snapshot import active_knowledge_snapshot
from backend.services.optimization.guideline_optimizer_rules import evaluate_guideline_optimizer_rules

AF_CRITERION_ID = (
    "crit_src_4_2_1_oral_anticoagulation_for_stroke_prevention_acc_aha_af_2023_acca9055"
)


@dataclass
class StagingCase:
    case_id: str
    description: str
    patient: dict[str, Any]
    medications: list[dict[str, Any]]
    risk_calculators: dict[str, Any]
    expected_governed: bool
    expected_disagreement_category: str | None = None


@dataclass
class StagingReport:
    cases: list[dict[str, Any]] = field(default_factory=list)
    disagreements: list[dict[str, Any]] = field(default_factory=list)

    @property
    def case_count(self) -> int:
        return len(self.cases)

    @property
    def disagreement_count(self) -> int:
        return len(self.disagreements)

    def to_dict(self) -> dict[str, Any]:
        return {
            "cases": self.cases,
            "disagreements": self.disagreements,
            "case_count": len(self.cases),
            "disagreement_count": len(self.disagreements),
        }


def _af_patient(*, sex: str | None, score: int | None = None, extra: dict | None = None) -> dict[str, Any]:
    patient = {
        "age": 76,
        "conditions": ["Atrial fibrillation (persistent)"],
    }
    if sex is not None:
        patient["sex"] = sex
    if extra:
        patient.update(extra)
    return patient


def staging_cases() -> list[StagingCase]:
    return [
        StagingCase("male_score_1_untreated", "Male CHA₂DS₂-VASc 1 without anticoagulant", _af_patient(sex="male"), [{"generic_name": "metoprolol"}], {"cha2ds2_vasc": {"score": 1}}, False),
        StagingCase("male_score_2_untreated", "Male CHA₂DS₂-VASc 2 without anticoagulant", _af_patient(sex="male"), [{"generic_name": "metoprolol"}], {"cha2ds2_vasc": {"score": 2}}, True),
        StagingCase("female_score_2_untreated", "Female CHA₂DS₂-VASc 2 without anticoagulant", _af_patient(sex="female"), [{"generic_name": "metoprolol"}], {"cha2ds2_vasc": {"score": 2}}, False, "legacy_false_positive"),
        StagingCase("female_score_3_untreated", "Female CHA₂DS₂-VASc 3 without anticoagulant", _af_patient(sex="female"), [{"generic_name": "metoprolol"}], {"cha2ds2_vasc": {"score": 3}}, True),
        StagingCase("male_score_2_warfarin", "Male score 2 with warfarin", _af_patient(sex="male"), [{"generic_name": "warfarin", "rxcui": "11289"}], {"cha2ds2_vasc": {"score": 2}}, False),
        StagingCase("male_score_2_eliquis_brand", "Male score 2 with brand apixaban", _af_patient(sex="male"), [{"generic_name": "apixaban", "raw_name": "Eliquis 5 mg", "rxcui": "1364430", "related_concepts": ["Direct Factor Xa Inhibitor"]}], {"cha2ds2_vasc": {"score": 2}}, False),
        StagingCase("male_score_2_dabigatran", "Male score 2 with dabigatran", _af_patient(sex="male"), [{"generic_name": "dabigatran", "rxcui": "1037042"}], {"cha2ds2_vasc": {"score": 2}}, False),
        StagingCase("unknown_sex_score_3", "Unknown sex with score 3", _af_patient(sex=None), [{"generic_name": "metoprolol"}], {"cha2ds2_vasc": {"score": 3}}, False, "patient-data deficiency"),
        StagingCase("female_missing_score", "Female missing CHA₂DS₂-VASc score", _af_patient(sex="female"), [{"generic_name": "metoprolol"}], {}, False, "patient-data deficiency"),
        StagingCase("male_score_2_combo_product", "Male score 2 with combination product containing apixaban", _af_patient(sex="male"), [{"generic_name": "apixaban", "raw_name": "Eliquis 5 mg + aspirin 81 mg", "rxcui": "1364430"}], {"cha2ds2_vasc": {"score": 2}}, False),
        StagingCase("male_score_2_ingredient_only", "Male score 2 with ingredient-only normalization", _af_patient(sex="male"), [{"generic_name": "rivaroxaban", "raw_name": "Xarelto 20 mg", "rxcui": "1114195"}], {"cha2ds2_vasc": {"score": 2}}, False),
        StagingCase("male_score_2_incomplete_normalization", "Male score 2 with incomplete normalization (no anticoagulant match)", _af_patient(sex="male"), [{"generic_name": "metoprolol", "raw_name": "Toprol XL 50 mg", "status": "found"}], {"cha2ds2_vasc": {"score": 2}}, True),
    ]


def _legacy_af_fired(
  *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    risk_calculators: dict[str, Any],
) -> bool:
    conditions = patient.get("conditions") or []
    route_ids = {route["route_id"] for route in resolve_active_routes(conditions, patient)}
    legacy_raw = evaluate_guideline_optimizer_rules(
        medications,
        patient,
        conditions=conditions,
        active_route_ids=route_ids,
        risk_calculators=risk_calculators,
    )
    findings = adapt_guideline_gap_report({"findings": legacy_raw})
    return any(item.rule_id == AF_ANTICOAGULATION_GAP_RULE_ID for item in findings)


def _governed_af_fired(
    *,
    patient: dict[str, Any],
    medications: list[dict[str, Any]],
    risk_calculators: dict[str, Any],
    snapshot,
) -> tuple[bool, dict[str, Any] | None]:
    findings = evaluate_governed_criteria(
        patient=patient,
        medications=medications,
        snapshot=snapshot,
        risk_calculators=risk_calculators,
    )
    match = next((item for item in findings if item.finding_id == AF_CRITERION_ID), None)
    return bool(match), (match.extra if match else None)


def run_parallel_staging_report(snapshot=None) -> StagingReport:
    snapshot = snapshot or active_knowledge_snapshot()
    if snapshot is None:
        raise RuntimeError("No active knowledge snapshot configured for parallel staging.")

    report = StagingReport()
    for case in staging_cases():
        governed_fired, governed_extra = _governed_af_fired(
            patient=case.patient,
            medications=case.medications,
            risk_calculators=case.risk_calculators,
            snapshot=snapshot,
        )
        legacy_fired = _legacy_af_fired(
            patient=case.patient,
            medications=case.medications,
            risk_calculators=case.risk_calculators,
        )
        case_result = {
            "case_id": case.case_id,
            "description": case.description,
            "expected_governed": case.expected_governed,
            "governed_fired": governed_fired,
            "legacy_fired": legacy_fired,
            "governed_extra": governed_extra,
            "passed": governed_fired == case.expected_governed,
        }
        report.cases.append(case_result)

        if legacy_fired != governed_fired:
            category = case.expected_disagreement_category
            if category is None:
                if legacy_fired and not governed_fired:
                    category = "legacy_false_positive"
                elif governed_fired and not legacy_fired:
                    category = "legacy_false_negative"
                else:
                    category = "governed_evaluator_defect"
            report.disagreements.append(
                {
                    "case_id": case.case_id,
                    "category": category,
                    "legacy_fired": legacy_fired,
                    "governed_fired": governed_fired,
                    "authoritative_result": "governed_source_extracted",
                    "documented": True,
                }
            )
    return report


def ensure_parallel_staging_env() -> None:
    os.environ["OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT"] = "snap_2026_08_guideline_af_v1"
    os.environ["OPENRX_GOVERNED_PARALLEL"] = "1"
    if "OPENRX_REQUIRE_GOVERNED_KNOWLEDGE" in os.environ:
        del os.environ["OPENRX_REQUIRE_GOVERNED_KNOWLEDGE"]
    active_knowledge_snapshot.cache_clear()
