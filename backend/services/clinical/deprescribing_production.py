"""Deprescribing production bridge — merge synthesis output with catalog attribution.

Catalog regimen resolution lives here (clinical layer), not in the CI family producer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.services.clinical.deprescribing_context import (
    DeprescribingContext,
    medication_names_for_finding,
    resolve_finding_family,
)
from backend.services.clinical.deprescribing_synthesis import (
    DeprescribingCandidate,
    DeprescribingSynthesisResult,
    synthesize_deprescribing_candidates,
)
from backend.services.clinical.regimen_rule_evaluators import (
    calculator_value,
    has_condition,
    match_regimen_catalog_rule,
    patient_on_oral_anticoagulant,
)
from backend.services.knowledge.deprescribing_catalog import load_deprescribing_catalog
from backend.services.med_name_normalize import canonical_medication_key

__all__ = [
    "DeprescribingProductionCandidate",
    "DeprescribingProductionResult",
    "build_deprescribing_production",
    "catalog_rule_dict_by_id",
]

_INDEPENDENT_CATALOG_REASON = "catalog_regimen_match_without_upstream_ci_finding"


@dataclass(frozen=True)
class DeprescribingProductionCandidate:
    catalog_rule_id: str
    medication_names: tuple[str, ...]
    supporting_finding_ids: tuple[str, ...]
    supporting_families: tuple[str, ...]
    independence_reason: str | None
    priority_score: float
    conflicts: tuple[str, ...]
    rationale_codes: tuple[str, ...]


@dataclass(frozen=True)
class DeprescribingProductionResult:
    candidates: tuple[DeprescribingProductionCandidate, ...]


def catalog_rule_dict_by_id(catalog: dict[str, Any], rule_id: str) -> dict[str, Any] | None:
    for rule in catalog.get("rules") or []:
        if rule.get("rule_id") == rule_id:
            return rule
    return None


def _finding_id(finding) -> str:
    return str(finding.finding_id or id(finding))


def _skip_anticoagulant_beers_review(
    rule: dict,
    *,
    patient: dict,
    medications: list[dict],
    risk_calculators: dict | None,
) -> bool:
    if rule.get("rule_id") != "oral_anticoagulants__geriatric_patients":
        return False
    if not has_condition(["atrial fibrillation", "afib", "a-fib"], patient):
        return False
    if not patient_on_oral_anticoagulant(medications):
        return False
    score = calculator_value(risk_calculators, "cha2ds2_vasc")
    return score is not None and score >= 2


def _medication_keys(names: tuple[str, ...]) -> set[str]:
    return {canonical_medication_key(name) for name in names if canonical_medication_key(name)}


def _supporting_evidence_for_medications(
    context: DeprescribingContext,
    medication_names: tuple[str, ...],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    target_keys = _medication_keys(medication_names)
    finding_ids: set[str] = set()
    families: set[str] = set()
    for finding in context.findings:
        matched = False
        for name in medication_names_for_finding(finding):
            if canonical_medication_key(name) in target_keys:
                matched = True
                break
        if not matched:
            continue
        finding_ids.add(_finding_id(finding))
        family = resolve_finding_family(finding)
        if family:
            families.add(family)
    return tuple(sorted(finding_ids)), tuple(sorted(families))


def _candidate_from_synthesis(candidate: DeprescribingCandidate) -> DeprescribingProductionCandidate | None:
    rule_id = _catalog_rule_id_for_synthesis_candidate(candidate)
    if rule_id is None:
        return None
    return DeprescribingProductionCandidate(
        catalog_rule_id=rule_id,
        medication_names=(candidate.medication_name,) if candidate.medication_name else (),
        supporting_finding_ids=candidate.supporting_finding_ids,
        supporting_families=candidate.supporting_families,
        independence_reason=None,
        priority_score=candidate.priority_score,
        conflicts=candidate.conflicts,
        rationale_codes=candidate.rationale_codes,
    )


def _catalog_rule_id_for_synthesis_candidate(candidate: DeprescribingCandidate) -> str | None:
    for code in candidate.rationale_codes:
        if code.startswith("family:"):
            family = code.split(":", 1)[1]
            mapped = _FAMILY_DEFAULT_RULE_IDS.get(family)
            if mapped:
                return mapped
    return None


_FAMILY_DEFAULT_RULE_IDS: dict[str, str] = {}


def _candidate_from_catalog_rule(
    *,
    rule: dict,
    medication_names: list[str],
    context: DeprescribingContext,
    synthesis_by_key: dict[str, DeprescribingCandidate],
) -> DeprescribingProductionCandidate:
    rule_id = str(rule["rule_id"])
    med_tuple = tuple(medication_names)
    supporting_ids, supporting_families = _supporting_evidence_for_medications(context, med_tuple)

    synthesis_match: DeprescribingCandidate | None = None
    for key in _medication_keys(med_tuple):
        if key in synthesis_by_key:
            synthesis_match = synthesis_by_key[key]
            break

    if synthesis_match is not None:
        supporting_ids = tuple(sorted(set(supporting_ids) | set(synthesis_match.supporting_finding_ids)))
        supporting_families = tuple(
            sorted(set(supporting_families) | set(synthesis_match.supporting_families))
        )

    independence_reason = None
    if not supporting_ids:
        independence_reason = _INDEPENDENT_CATALOG_REASON

    priority_score = synthesis_match.priority_score if synthesis_match else float(rule.get("priority", 1))
    conflicts = synthesis_match.conflicts if synthesis_match else ()
    rationale_codes = synthesis_match.rationale_codes if synthesis_match else (f"catalog:{rule_id}",)

    return DeprescribingProductionCandidate(
        catalog_rule_id=rule_id,
        medication_names=med_tuple,
        supporting_finding_ids=supporting_ids,
        supporting_families=supporting_families,
        independence_reason=independence_reason,
        priority_score=priority_score,
        conflicts=conflicts,
        rationale_codes=rationale_codes,
    )


def _resolve_catalog_candidates(
    context: DeprescribingContext,
    synthesis: DeprescribingSynthesisResult,
    *,
    medications: list[dict],
    patient: dict,
    risk_calculators: dict | None,
) -> list[DeprescribingProductionCandidate]:
    catalog = load_deprescribing_catalog()
    synthesis_by_key = {candidate.medication_key: candidate for candidate in synthesis.candidates}
    candidates: list[DeprescribingProductionCandidate] = []
    for rule in catalog.get("rules") or []:
        matched, med_names = match_regimen_catalog_rule(
            rule,
            medications,
            patient,
            risk_calculators=risk_calculators,
        )
        if not matched:
            continue
        if _skip_anticoagulant_beers_review(
            rule,
            patient=patient,
            medications=medications,
            risk_calculators=risk_calculators,
        ):
            continue
        candidates.append(
            _candidate_from_catalog_rule(
                rule=rule,
                medication_names=med_names,
                context=context,
                synthesis_by_key=synthesis_by_key,
            )
        )
    return candidates


def _merge_production_candidates(
    catalog_candidates: list[DeprescribingProductionCandidate],
    synthesis_candidates: tuple[DeprescribingProductionCandidate, ...],
) -> tuple[DeprescribingProductionCandidate, ...]:
    merged: dict[str, DeprescribingProductionCandidate] = {}
    for candidate in catalog_candidates:
        merged[candidate.catalog_rule_id] = candidate
    for candidate in synthesis_candidates:
        existing = merged.get(candidate.catalog_rule_id)
        if existing is None:
            merged[candidate.catalog_rule_id] = candidate
            continue
        merged[candidate.catalog_rule_id] = DeprescribingProductionCandidate(
            catalog_rule_id=candidate.catalog_rule_id,
            medication_names=existing.medication_names or candidate.medication_names,
            supporting_finding_ids=tuple(
                sorted(set(existing.supporting_finding_ids) | set(candidate.supporting_finding_ids))
            ),
            supporting_families=tuple(
                sorted(set(existing.supporting_families) | set(candidate.supporting_families))
            ),
            independence_reason=existing.independence_reason if existing.independence_reason else candidate.independence_reason,
            priority_score=max(existing.priority_score, candidate.priority_score),
            conflicts=tuple(sorted(set(existing.conflicts) | set(candidate.conflicts))),
            rationale_codes=tuple(sorted(set(existing.rationale_codes) | set(candidate.rationale_codes))),
        )

    catalog_order = [
        str(rule["rule_id"])
        for rule in (load_deprescribing_catalog().get("rules") or [])
    ]
    order_index = {rule_id: index for index, rule_id in enumerate(catalog_order)}
    return tuple(
        sorted(
            merged.values(),
            key=lambda candidate: (
                order_index.get(candidate.catalog_rule_id, len(catalog_order)),
                candidate.catalog_rule_id,
            ),
        )
    )


def build_deprescribing_production(
    context: DeprescribingContext,
    synthesis: DeprescribingSynthesisResult,
    *,
    medications: list[dict],
    patient: dict | None = None,
    risk_calculators: dict | None = None,
) -> DeprescribingProductionResult:
    patient = patient or {}
    synthesis_production = tuple(
        candidate
        for candidate in (_candidate_from_synthesis(item) for item in synthesis.candidates)
        if candidate is not None
    )
    catalog_candidates = _resolve_catalog_candidates(
        context,
        synthesis,
        medications=medications,
        patient=patient,
        risk_calculators=risk_calculators,
    )
    return DeprescribingProductionResult(
        candidates=_merge_production_candidates(catalog_candidates, synthesis_production),
    )


def prepare_deprescribing_production(
    context: DeprescribingContext,
    *,
    medications: list[dict],
    patient: dict | None = None,
    risk_calculators: dict | None = None,
) -> DeprescribingProductionResult:
    synthesis = synthesize_deprescribing_candidates(context)
    return build_deprescribing_production(
        context,
        synthesis,
        medications=medications,
        patient=patient,
        risk_calculators=risk_calculators,
    )
