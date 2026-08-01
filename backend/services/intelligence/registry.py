"""Canonical Clinical Intelligence platform registry.

This module is the single source of truth for CI-owned finding families, their
producer/stage modules, and the report attributes exposed on ``ClinicalIntelligenceResult``.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, fields
from typing import Iterable

from backend.services.intelligence.context import ClinicalIntelligenceResult

FORBIDDEN_REGISTRY_MODULE_MARKERS = (
    "legacy_adapter",
    "services.safety",
)

# Secondary report emitted by the hepatic dose stage alongside ``hepatic_dose_report``.
HEPATIC_OVERRIDE_REPORT_ATTRIBUTE = "hepatic_override_report"

_STAGE_TRACE_OVERRIDES = {
    "allergies": "allergy",
    "contraindications": "contraindication",
    "interactions": "interaction",
}

# Families declared in the registry before producer/stage wiring lands.
PENDING_WIRING_FAMILIES: frozenset[str] = frozenset()

# Wired in CI but not yet consumed by the report generator.
GENERATOR_PENDING_REPORT_FAMILIES: frozenset[str] = frozenset({
    "substance_related_risk",
})

# Families with live CI stages that do not yet emit findings.
NON_FINDING_EMITTING_FAMILIES: frozenset[str] = frozenset({
    "duplicate_therapy",
    "clinical_recommendations",
})

# Family #13 emits recommendations, not findings.
RECOMMENDATION_EMITTING_FAMILIES: frozenset[str] = frozenset({
    "clinical_recommendations",
})

# CI finding families that deprescribing may consume as structured evidence (not re-detect).
DEPRESCRIBING_CI_INPUT_FAMILIES: frozenset[str] = frozenset({
    "geriatric_safety",
    "interaction",
    "duplicate_therapy",
    "contraindication",
    "renal_dose",
    "hepatic_dose",
    "pregnancy_dose",
    "reproductive_safety",
    "lactation_guidance",
})


@dataclass(frozen=True)
class ClinicalIntelligenceFamily:
    finding_family: str
    producer_module: str
    stage_module: str
    report_attribute: str
    engine: str = "clinical_intelligence"


CLINICAL_INTELLIGENCE_REGISTRY: dict[str, ClinicalIntelligenceFamily] = {
    "duplicate_therapy": ClinicalIntelligenceFamily(
        finding_family="duplicate_therapy",
        producer_module="backend.services.intelligence.families.duplicate_therapy",
        stage_module="backend.services.intelligence.stages.duplicate_therapy",
        report_attribute="duplicate_therapy_report",
    ),
    "allergy": ClinicalIntelligenceFamily(
        finding_family="allergy",
        producer_module="backend.services.intelligence.families.allergies",
        stage_module="backend.services.intelligence.stages.allergies",
        report_attribute="allergy_report",
    ),
    "interaction": ClinicalIntelligenceFamily(
        finding_family="interaction",
        producer_module="backend.services.intelligence.families.interactions",
        stage_module="backend.services.intelligence.stages.interactions",
        report_attribute="interaction_report",
    ),
    "contraindication": ClinicalIntelligenceFamily(
        finding_family="contraindication",
        producer_module="backend.services.intelligence.families.contraindications",
        stage_module="backend.services.intelligence.stages.contraindications",
        report_attribute="contraindication_report",
    ),
    "renal_dose": ClinicalIntelligenceFamily(
        finding_family="renal_dose",
        producer_module="backend.services.intelligence.families.renal_dosing",
        stage_module="backend.services.intelligence.stages.renal_dosing",
        report_attribute="renal_dose_report",
    ),
    "hepatic_dose": ClinicalIntelligenceFamily(
        finding_family="hepatic_dose",
        producer_module="backend.services.intelligence.families.hepatic_dosing",
        stage_module="backend.services.intelligence.stages.hepatic_dosing",
        report_attribute="hepatic_dose_report",
    ),
    "pregnancy_dose": ClinicalIntelligenceFamily(
        finding_family="pregnancy_dose",
        producer_module="backend.services.intelligence.families.pregnancy_dosing",
        stage_module="backend.services.intelligence.stages.pregnancy_dosing",
        report_attribute="pregnancy_dose_adjustment_report",
    ),
    "reproductive_safety": ClinicalIntelligenceFamily(
        finding_family="reproductive_safety",
        producer_module="backend.services.intelligence.families.reproductive_safety",
        stage_module="backend.services.intelligence.stages.reproductive_safety",
        report_attribute="reproductive_safety_report",
    ),
    "lactation_guidance": ClinicalIntelligenceFamily(
        finding_family="lactation_guidance",
        producer_module="backend.services.intelligence.families.lactation_guidance",
        stage_module="backend.services.intelligence.stages.lactation_guidance",
        report_attribute="lactation_report",
    ),
    "geriatric_safety": ClinicalIntelligenceFamily(
        finding_family="geriatric_safety",
        producer_module="backend.services.intelligence.families.geriatric_safety",
        stage_module="backend.services.intelligence.stages.geriatric_safety",
        report_attribute="geriatric_safety_report",
    ),
    "deprescribing": ClinicalIntelligenceFamily(
        finding_family="deprescribing",
        producer_module="backend.services.intelligence.families.deprescribing",
        stage_module="backend.services.intelligence.stages.deprescribing",
        report_attribute="deprescribing_report",
    ),
    "guideline_gaps": ClinicalIntelligenceFamily(
        finding_family="guideline_gaps",
        producer_module="backend.services.intelligence.families.guideline_gaps",
        stage_module="backend.services.intelligence.stages.guideline_gaps",
        report_attribute="guideline_gaps_report",
    ),
    "clinical_recommendations": ClinicalIntelligenceFamily(
        finding_family="clinical_recommendations",
        producer_module="backend.services.intelligence.families.clinical_recommendations",
        stage_module="backend.services.intelligence.stages.clinical_recommendations",
        report_attribute="clinical_recommendations_report",
    ),
    "substance_related_risk": ClinicalIntelligenceFamily(
        finding_family="substance_related_risk",
        producer_module="backend.services.intelligence.families.substance_related_risk",
        stage_module="backend.services.intelligence.stages.substance_related_risk",
        report_attribute="substance_related_risk_report",
    ),
}

FINDING_EMITTING_FAMILIES = frozenset(
    family
    for family in CLINICAL_INTELLIGENCE_REGISTRY
    if family not in NON_FINDING_EMITTING_FAMILIES
)


def registry_entries() -> tuple[ClinicalIntelligenceFamily, ...]:
    return tuple(CLINICAL_INTELLIGENCE_REGISTRY.values())


def implemented_registry_entries() -> tuple[ClinicalIntelligenceFamily, ...]:
    """Registry entries whose producer/stage modules and CI result wiring are live."""
    return tuple(
        entry
        for family, entry in CLINICAL_INTELLIGENCE_REGISTRY.items()
        if family not in PENDING_WIRING_FAMILIES
    )


def stage_trace_for(entry: ClinicalIntelligenceFamily) -> str:
    short_name = entry.stage_module.rsplit(".", 1)[-1]
    return _STAGE_TRACE_OVERRIDES.get(short_name, short_name)


def render_registry_markdown_table() -> str:
    """Render the canonical CI family map for documentation and regression tests."""
    header = (
        "| Finding family | Producer module | Stage module | Report attribute | Engine |\n"
        "|----------------|-----------------|--------------|------------------|--------|"
    )
    rows = []
    for entry in registry_entries():
        rows.append(
            f"| `{entry.finding_family}` | `{entry.producer_module}` | "
            f"`{entry.stage_module}` | `{entry.report_attribute}` | `{entry.engine}` |"
        )
    return "\n".join([header, *rows])


def validate_clinical_intelligence_registry() -> None:
    """Validate registry invariants. Call explicitly from tests or diagnostics."""
    errors: list[str] = []

    if len(CLINICAL_INTELLIGENCE_REGISTRY) != 14:
        errors.append(
            f"expected exactly 14 registry entries, found {len(CLINICAL_INTELLIGENCE_REGISTRY)}",
        )

    report_attributes = [entry.report_attribute for entry in registry_entries()]
    if len(report_attributes) != len(set(report_attributes)):
        errors.append("report attributes must be unique across registry entries")

    producer_modules = [entry.producer_module for entry in registry_entries()]
    if len(producer_modules) != len(set(producer_modules)):
        errors.append("producer modules must be unique across registry entries")

    stage_modules = [entry.stage_module for entry in registry_entries()]
    if len(stage_modules) != len(set(stage_modules)):
        errors.append("stage modules must be unique across registry entries")

    result_fields = {field.name for field in fields(ClinicalIntelligenceResult)}
    for key, entry in CLINICAL_INTELLIGENCE_REGISTRY.items():
        if key != entry.finding_family:
            errors.append(
                f"registry key {key!r} does not match finding_family {entry.finding_family!r}",
            )
        if entry.engine != "clinical_intelligence":
            errors.append(f"{entry.finding_family}: engine must be clinical_intelligence")
        for marker in FORBIDDEN_REGISTRY_MODULE_MARKERS:
            if marker in entry.producer_module or marker in entry.stage_module:
                errors.append(
                    f"{entry.finding_family}: forbidden module marker {marker!r} in registry path",
                )
        if entry.report_attribute not in result_fields:
            if entry.finding_family in PENDING_WIRING_FAMILIES:
                continue
            errors.append(
                f"{entry.finding_family}: report attribute {entry.report_attribute!r} "
                "missing from ClinicalIntelligenceResult",
            )
        if entry.finding_family in PENDING_WIRING_FAMILIES:
            continue
        for module_path in (entry.producer_module, entry.stage_module):
            try:
                importlib.import_module(module_path)
            except Exception as exc:  # pragma: no cover - surfaced as validation error
                errors.append(f"failed to import {module_path!r}: {exc}")

    if HEPATIC_OVERRIDE_REPORT_ATTRIBUTE not in result_fields:
        errors.append(
            f"secondary hepatic report attribute {HEPATIC_OVERRIDE_REPORT_ATTRIBUTE!r} "
            "missing from ClinicalIntelligenceResult",
        )

    if errors:
        raise ValueError("Clinical Intelligence registry validation failed:\n- " + "\n- ".join(errors))


def registered_report_attributes(*, include_secondary: bool = False) -> tuple[str, ...]:
    attributes: list[str] = [entry.report_attribute for entry in registry_entries()]
    if include_secondary:
        attributes.append(HEPATIC_OVERRIDE_REPORT_ATTRIBUTE)
    return tuple(attributes)


def iter_finding_emitting_families() -> Iterable[ClinicalIntelligenceFamily]:
    for family in FINDING_EMITTING_FAMILIES:
        yield CLINICAL_INTELLIGENCE_REGISTRY[family]
