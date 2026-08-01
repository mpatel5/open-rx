"""Clinical Intelligence pipeline context and results."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.models.finding import Finding
from backend.models.knowledge_record import KnowledgeBundle
from backend.models.reasoning_graph import ReasoningGraph
from backend.models.recommendation_contract import ClinicalRecommendation


@dataclass
class ClinicalIntelligenceContext:
    normalized_result: dict[str, Any]
    patient: dict[str, Any]
    medications: list[dict[str, Any]]
    patient_for_calculators: dict[str, Any] | None = None
    ascvd_result: dict[str, Any] | None = None
    risk_calculators: dict[str, Any] | None = None
    dailymed_cache: dict[str, Any] = field(default_factory=dict)
    label_sections_cache: dict[str, Any] = field(default_factory=dict)
    medlineplus_cache: dict[str, Any] = field(default_factory=dict)
    active_routes: list[dict[str, Any]] = field(default_factory=list)
    dose_adjustment_report: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClinicalIntelligenceResult:
    findings: list[Finding]
    patient_facts: dict[str, Any] = field(default_factory=dict)
    calculated_values: dict[str, Any] = field(default_factory=dict)
    knowledge_bundles: list[KnowledgeBundle] = field(default_factory=list)
    reasoning_graph: ReasoningGraph | None = None
    governed_slice_parity: dict[str, Any] | None = None
    stage_trace: list[str] = field(default_factory=list)
    allergy_report: dict[str, Any] = field(default_factory=dict)
    lactation_report: dict[str, Any] = field(default_factory=dict)
    duplicate_therapy_report: dict[str, Any] = field(default_factory=dict)
    contraindication_report: dict[str, Any] = field(default_factory=dict)
    interaction_report: dict[str, Any] = field(default_factory=dict)
    renal_dose_report: dict[str, Any] = field(default_factory=dict)
    hepatic_dose_report: dict[str, Any] = field(default_factory=dict)
    hepatic_override_report: dict[str, Any] = field(default_factory=dict)
    pregnancy_dose_adjustment_report: dict[str, Any] = field(default_factory=dict)
    reproductive_safety_report: dict[str, Any] = field(default_factory=dict)
    geriatric_safety_report: dict[str, Any] = field(default_factory=dict)
    deprescribing_report: dict[str, Any] = field(default_factory=dict)
    guideline_gaps_report: dict[str, Any] = field(default_factory=dict)
    clinical_recommendations: list[ClinicalRecommendation] = field(default_factory=list)
    clinical_recommendations_report: dict[str, Any] = field(default_factory=dict)
    substance_related_risk_report: dict[str, Any] = field(default_factory=dict)
