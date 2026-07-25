"""Deprescribing catalog accessors — immutable static knowledge only."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.reference_db import load_deprescribing_rules_catalog
from backend.services.knowledge.deprescribing_rules import (
    DEPRESCRIBING_COVERAGE_NOTE,
    DeprescribingEvidenceDefaults,
    DeprescribingMatcher,
    DeprescribingRule,
    DeprescribingTaperMetadata,
    framework_for_source,
    priority_for_severity,
    rationale_code_for_rule,
    taper_metadata_for_classes,
    taper_required_for_action,
    withdrawal_risk_for_classes,
)

__all__ = [
    "DeprescribingCatalogEntry",
    "DeprescribingEvaluationGate",
    "catalog_version",
    "deprescribing_catalog_entries",
    "deprescribing_coverage_note",
    "deprescribing_evidence_defaults",
    "deprescribing_rules",
    "load_deprescribing_catalog",
]

_CATALOG_ENTRIES: tuple["DeprescribingCatalogEntry", ...] | None = None


@dataclass(frozen=True)
class DeprescribingEvaluationGate:
    """Static gate keys used by legacy matching — not patient state."""

    min_age: int | None = None
    min_duration_days: int | None = None
    condition_keywords: tuple[str, ...] = ()
    calculator_requirements: tuple[tuple[str, int], ...] = ()
    requires_multiple_opioids: bool = False
    requires_duplicate_sedating_prn: bool = False
    requires_sliding_scale_only: bool = False
    min_anticholinergic_burden: int | None = None


@dataclass(frozen=True)
class DeprescribingCatalogEntry:
    rule: DeprescribingRule
    matcher: DeprescribingMatcher
    evaluation_gate: DeprescribingEvaluationGate
    framework: str
    framework_label: str
    severity: str
    withdrawal_risk: str
    taper_metadata: DeprescribingTaperMetadata | None
    source: str
    version: str
    evidence_id: str
    reference_url: str
    reason: str
    recommendation: str


def _tuple_str(values: Any) -> tuple[str, ...]:
    return tuple(str(value) for value in (values or []) if str(value).strip())


def _medication_classes(raw_rule: dict[str, Any]) -> tuple[str, ...]:
    classes = [
        *_tuple_str(raw_rule.get("ingredient_keywords")),
        *_tuple_str(raw_rule.get("rxclass_keywords")),
    ]
    return tuple(dict.fromkeys(classes))


def _matcher_from_raw(raw_rule: dict[str, Any]) -> DeprescribingMatcher:
    return DeprescribingMatcher(
        ingredient_keywords=_tuple_str(raw_rule.get("ingredient_keywords")),
        rxclass_keywords=_tuple_str(raw_rule.get("rxclass_keywords")),
        ingredient_rxcuis=_tuple_str(raw_rule.get("ingredient_rxcuis")),
        absent_ingredient_keywords=_tuple_str(raw_rule.get("absent_ingredient_keywords")),
        absent_rxclass_keywords=_tuple_str(raw_rule.get("absent_rxclass_keywords")),
    )


def _evaluation_gate_from_raw(raw_rule: dict[str, Any]) -> DeprescribingEvaluationGate:
    calculator_requirements: list[tuple[str, int]] = []
    calculator_gate = raw_rule.get("requires_calculator") or {}
    gte = calculator_gate.get("cha2ds2_vasc_gte")
    if gte is not None:
        calculator_requirements.append(("cha2ds2_vasc", int(gte)))

    min_age = raw_rule.get("requires_age_gte")
    return DeprescribingEvaluationGate(
        min_age=int(min_age) if min_age is not None else None,
        min_duration_days=(
            int(raw_rule["requires_duration_days_gte"])
            if raw_rule.get("requires_duration_days_gte") is not None
            else None
        ),
        condition_keywords=_tuple_str(raw_rule.get("requires_condition_keywords")),
        calculator_requirements=tuple(calculator_requirements),
        requires_multiple_opioids=bool(raw_rule.get("requires_multiple_opioids")),
        requires_duplicate_sedating_prn=bool(raw_rule.get("requires_duplicate_sedating_prn")),
        requires_sliding_scale_only=bool(raw_rule.get("requires_sliding_scale_only")),
        min_anticholinergic_burden=(
            int(raw_rule["requires_anticholinergic_burden_gte"])
            if raw_rule.get("requires_anticholinergic_burden_gte") is not None
            else None
        ),
    )


def _entry_from_raw(
    raw_rule: dict[str, Any],
    *,
    catalog_version: str,
    evidence_defaults: DeprescribingEvidenceDefaults,
) -> DeprescribingCatalogEntry:
    medication_classes = _medication_classes(raw_rule)
    action_type = str(raw_rule.get("action") or "deprescribe")
    source = str(raw_rule.get("source") or evidence_defaults.source)
    framework = framework_for_source(source)
    taper_required = taper_required_for_action(action_type)
    taper_metadata = taper_metadata_for_classes(
        medication_classes,
        action_type=action_type,
    )
    if taper_required and taper_metadata is None:
        taper_metadata = taper_metadata_for_classes(
            ("gradual_reduction",),
            action_type=action_type,
        )

    rule = DeprescribingRule(
        rule_id=str(raw_rule["rule_id"]),
        medication_classes=medication_classes,
        rationale_code=rationale_code_for_rule(str(raw_rule["rule_id"])),
        action_type=action_type,
        priority=priority_for_severity(raw_rule.get("severity")),
        taper_required=taper_required,
        source_id=source,
    )
    return DeprescribingCatalogEntry(
        rule=rule,
        matcher=_matcher_from_raw(raw_rule),
        evaluation_gate=_evaluation_gate_from_raw(raw_rule),
        framework=framework,
        framework_label=source,
        severity=str(raw_rule.get("severity") or "low"),
        withdrawal_risk=withdrawal_risk_for_classes(medication_classes),
        taper_metadata=taper_metadata,
        source=source,
        version=catalog_version,
        evidence_id=str(raw_rule["rule_id"]),
        reference_url=str(
            raw_rule.get("reference_url")
            or evidence_defaults.reference_url
        ),
        reason=str(raw_rule.get("reason") or ""),
        recommendation=str(raw_rule.get("recommendation") or ""),
    )


def _evidence_defaults_from_raw(raw_catalog: dict[str, Any]) -> DeprescribingEvidenceDefaults:
    defaults = raw_catalog.get("evidence_defaults") or {}
    return DeprescribingEvidenceDefaults(
        source=str(defaults.get("source") or "Deprescribing catalog"),
        reference_url=str(defaults.get("reference_url") or ""),
        citation=str(defaults.get("citation") or ""),
        last_reviewed=str(defaults.get("last_reviewed") or ""),
        evidence_level=str(defaults.get("evidence_level") or "guideline"),
    )


def _build_catalog_entries(raw_catalog: dict[str, Any]) -> tuple[DeprescribingCatalogEntry, ...]:
    version = str(raw_catalog.get("catalog_version") or "")
    evidence_defaults = _evidence_defaults_from_raw(raw_catalog)
    return tuple(
        _entry_from_raw(raw_rule, catalog_version=version, evidence_defaults=evidence_defaults)
        for raw_rule in (raw_catalog.get("rules") or [])
    )


def load_deprescribing_catalog() -> dict[str, Any]:
    return load_deprescribing_rules_catalog()


def deprescribing_catalog_entries() -> tuple[DeprescribingCatalogEntry, ...]:
    global _CATALOG_ENTRIES
    if _CATALOG_ENTRIES is None:
        _CATALOG_ENTRIES = _build_catalog_entries(load_deprescribing_catalog())
    return _CATALOG_ENTRIES


def deprescribing_rules() -> tuple[DeprescribingRule, ...]:
    return tuple(entry.rule for entry in deprescribing_catalog_entries())


def catalog_version() -> str:
    return str(load_deprescribing_catalog().get("catalog_version") or "")


def deprescribing_coverage_note() -> str:
    return DEPRESCRIBING_COVERAGE_NOTE


def deprescribing_evidence_defaults() -> DeprescribingEvidenceDefaults:
    return _evidence_defaults_from_raw(load_deprescribing_catalog())
