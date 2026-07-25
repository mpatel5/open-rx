"""Neutral deprescribing candidate synthesis from upstream Clinical Intelligence findings.

Consumes ``DeprescribingContext`` and returns ranked candidate objects only.
No Finding emission, report dictionaries, or patient-facing recommendations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.models.finding import Finding, SEVERITY_RANK
from backend.services.clinical.deprescribing_context import (
    DeprescribingContext,
    findings_by_medication,
    medication_names_for_finding,
    resolve_finding_family,
)
from backend.services.intelligence.registry import DEPRESCRIBING_CI_INPUT_FAMILIES
from backend.services.med_name_normalize import canonical_medication_key

__all__ = [
    "DeprescribingCandidate",
    "DeprescribingSynthesisDiagnostics",
    "DeprescribingSynthesisResult",
    "synthesize_deprescribing_candidates",
]

_CONTINUATION_ACTIONS = frozenset({"continue", "start", "initiate", "maintain"})
_DEPRESCRIBE_ACTIONS = frozenset({"deprescribe", "reduce", "review", "review_continuation", "stop", "taper"})


@dataclass(frozen=True)
class DeprescribingCandidate:
    medication_key: str
    medication_name: str
    supporting_finding_ids: tuple[str, ...]
    supporting_families: tuple[str, ...]
    risk_score: float
    benefit_score: float
    priority_score: float
    conflicts: tuple[str, ...]
    rationale_codes: tuple[str, ...]


@dataclass(frozen=True)
class DeprescribingSynthesisDiagnostics:
    ignored_finding_ids: tuple[str, ...]
    ignored_families: tuple[str, ...]
    unsupported_finding_count: int


@dataclass(frozen=True)
class DeprescribingSynthesisResult:
    candidates: tuple[DeprescribingCandidate, ...]
    diagnostics: DeprescribingSynthesisDiagnostics


def _finding_id(finding: Finding) -> str:
    return str(finding.finding_id or id(finding))


def _severity_weight(finding: Finding) -> float:
    return float(SEVERITY_RANK.get(str(finding.severity or "low").lower(), 1))


def _finding_action(finding: Finding) -> str | None:
    action = (finding.extra or {}).get("action")
    if action:
        return str(action).strip().lower()
    return None


def _partition_findings(
    context: DeprescribingContext,
) -> tuple[dict[str, tuple[Finding, ...]], DeprescribingSynthesisDiagnostics]:
    ignored_ids: list[str] = []
    ignored_families: set[str] = set()
    supported = findings_by_medication(context)
    for finding in context.findings:
        family = resolve_finding_family(finding)
        if family in DEPRESCRIBING_CI_INPUT_FAMILIES:
            continue
        ignored_ids.append(_finding_id(finding))
        if family:
            ignored_families.add(family)
    diagnostics = DeprescribingSynthesisDiagnostics(
        ignored_finding_ids=tuple(sorted(set(ignored_ids))),
        ignored_families=tuple(sorted(ignored_families)),
        unsupported_finding_count=len(ignored_ids),
    )
    return supported, diagnostics


def _dedupe_findings(findings: tuple[Finding, ...]) -> tuple[Finding, ...]:
    seen: set[str] = set()
    ordered: list[Finding] = []
    for finding in findings:
        finding_id = _finding_id(finding)
        if finding_id in seen:
            continue
        seen.add(finding_id)
        ordered.append(finding)
    return tuple(ordered)


def _detect_conflicts(findings: tuple[Finding, ...]) -> tuple[str, ...]:
    actions = {_finding_action(finding) for finding in findings}
    actions.discard(None)
    conflicts: list[str] = []
    if actions & _CONTINUATION_ACTIONS and actions & _DEPRESCRIBE_ACTIONS:
        conflicts.append("mixed_continuation_and_deprescribe_actions")
    families = {resolve_finding_family(finding) for finding in findings}
    if "contraindication" in families and "pregnancy_dose" in families:
        conflicts.append("contraindication_and_pregnancy_dose")
    return tuple(conflicts)


def _rationale_codes(findings: tuple[Finding, ...]) -> tuple[str, ...]:
    codes: set[str] = set()
    for finding in findings:
        family = resolve_finding_family(finding)
        if family:
            codes.add(f"family:{family}")
        severity = str(finding.severity or "low").lower()
        codes.add(f"severity:{severity}")
        action = _finding_action(finding)
        if action:
            codes.add(f"action:{action}")
    if len(findings) > 1:
        codes.add("multi_signal")
    return tuple(sorted(codes))


def _benefit_score(findings: tuple[Finding, ...]) -> float:
    score = 0.0
    for finding in findings:
        action = _finding_action(finding)
        if action in _CONTINUATION_ACTIONS:
            score += _severity_weight(finding)
    return score


def _risk_score(findings: tuple[Finding, ...]) -> float:
    return sum(_severity_weight(finding) for finding in findings)


def _priority_score(
    *,
    risk_score: float,
    benefit_score: float,
    supporting_families: tuple[str, ...],
    supporting_finding_ids: tuple[str, ...],
) -> float:
    family_bonus = float(len(supporting_families)) * 0.5
    signal_bonus = float(len(supporting_finding_ids)) * 0.25
    return risk_score + family_bonus + signal_bonus - benefit_score


def _medication_name_for_key(context: DeprescribingContext, medication_key: str) -> str:
    for medication in context.medications:
        if medication.medication_key == medication_key:
            return medication.medication_name
    for finding in context.findings:
        for medication_name in medication_names_for_finding(finding):
            if canonical_medication_key(medication_name) == medication_key:
                return medication_name
    return medication_key


def _build_candidate(
    context: DeprescribingContext,
    medication_key: str,
    findings: tuple[Finding, ...],
) -> DeprescribingCandidate | None:
    deduped = _dedupe_findings(findings)
    if not deduped:
        return None

    supporting_finding_ids = tuple(sorted({_finding_id(finding) for finding in deduped}))
    supporting_families = tuple(
        sorted({family for family in (resolve_finding_family(finding) for finding in deduped) if family})
    )
    if not supporting_finding_ids or not supporting_families:
        return None

    risk_score = _risk_score(deduped)
    benefit_score = _benefit_score(deduped)
    priority_score = _priority_score(
        risk_score=risk_score,
        benefit_score=benefit_score,
        supporting_families=supporting_families,
        supporting_finding_ids=supporting_finding_ids,
    )
    return DeprescribingCandidate(
        medication_key=medication_key,
        medication_name=_medication_name_for_key(context, medication_key),
        supporting_finding_ids=supporting_finding_ids,
        supporting_families=supporting_families,
        risk_score=risk_score,
        benefit_score=benefit_score,
        priority_score=priority_score,
        conflicts=_detect_conflicts(deduped),
        rationale_codes=_rationale_codes(deduped),
    )


def synthesize_deprescribing_candidates(
    context: DeprescribingContext,
    *,
    min_supporting_findings: int = 1,
) -> DeprescribingSynthesisResult:
    grouped, diagnostics = _partition_findings(context)
    candidates: list[DeprescribingCandidate] = []
    for medication_key, findings in grouped.items():
        if len(findings) < min_supporting_findings:
            continue
        candidate = _build_candidate(context, medication_key, findings)
        if candidate is not None:
            candidates.append(candidate)

    candidates.sort(
        key=lambda candidate: (
            -candidate.priority_score,
            -len(candidate.supporting_finding_ids),
            -len(candidate.supporting_families),
            candidate.medication_key,
        )
    )
    return DeprescribingSynthesisResult(
        candidates=tuple(candidates),
        diagnostics=diagnostics,
    )
