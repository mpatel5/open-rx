"""Clinical Intelligence pipeline orchestrator."""

from __future__ import annotations

from backend.models.reasoning_graph import ReasoningGraph
from backend.services.intelligence.context import ClinicalIntelligenceContext, ClinicalIntelligenceResult
from backend.services.intelligence.legacy_adapter import LegacyClinicalAdapter, LegacyClinicalBundle
from backend.services.intelligence.families.allergies import findings_to_allergy_report
from backend.services.intelligence.stages.allergies import run_allergy_stage
from backend.services.intelligence.stages.contraindications import run_contraindication_stage
from backend.services.intelligence.stages.duplicate_therapy import run_duplicate_therapy_stage
from backend.services.intelligence.stages.interactions import run_interaction_stage
from backend.services.intelligence.stages.deprescribing import run_deprescribing_stage
from backend.services.intelligence.stages.guideline_gaps import run_guideline_gaps_stage
from backend.services.intelligence.stages.clinical_recommendations import run_clinical_recommendations_stage
from backend.services.intelligence.stages.geriatric_safety import run_geriatric_safety_stage
from backend.services.intelligence.stages.hepatic_dosing import run_hepatic_dosing_stage
from backend.services.intelligence.stages.lactation_guidance import run_lactation_guidance_stage
from backend.services.intelligence.stages.pregnancy_dosing import run_pregnancy_dosing_stage
from backend.services.intelligence.stages.reproductive_safety import run_reproductive_safety_stage
from backend.services.intelligence.stages.renal_dosing import run_renal_dosing_stage
from backend.services.intelligence.stages.substance_related_risk import run_substance_related_risk_stage
from backend.services.intelligence.stages.calculate import calculate_patient_values
from backend.services.intelligence.stages.compare import compare_workflows
from backend.services.intelligence.stages.infer import infer_findings
from backend.services.intelligence.stages.match import match_workflows
from backend.services.intelligence.stages.merge import merge_findings
from backend.services.intelligence.stages.normalize import normalize_patient_facts
from backend.services.intelligence.stages.resolve import resolve_knowledge
from backend.services.intelligence.stage_gates import (
    should_run_geriatric_stage,
    should_run_lactation_stage,
    should_run_pregnancy_dosing_stage,
    should_run_reproductive_safety_stage,
)
from backend.services.intelligence.families.lactation_guidance import EMPTY_LACTATION_REPORT
from backend.services.intelligence.families.pregnancy_dosing import EMPTY_PREGNANCY_DOSE_REPORT
from backend.services.intelligence.families.reproductive_safety import EMPTY_REPRODUCTIVE_SAFETY_REPORT
from backend.services.intelligence.families.geriatric_safety import EMPTY_GERIATRIC_SAFETY_REPORT
from backend.services.intelligence.families.substance_related_risk import EMPTY_SUBSTANCE_RELATED_RISK_REPORT
from backend.services.recommendations.apply import apply_recommendations_to_findings


class ClinicalIntelligencePipeline:
    """
    Generic clinical reasoning pipeline.

    Slice 1 delegates match/compare to legacy adapters while establishing stage boundaries.
    """

    def __init__(self, *, legacy_adapter: LegacyClinicalAdapter | None = None) -> None:
        self._legacy_adapter = legacy_adapter or LegacyClinicalAdapter()

    def run(
        self,
        context: ClinicalIntelligenceContext,
        *,
        legacy_bundle: LegacyClinicalBundle,
    ) -> ClinicalIntelligenceResult:
        trace: list[str] = []

        patient_facts = normalize_patient_facts(
            patient=context.patient,
            medications=context.medications,
        )
        trace.append("normalize")

        calculators_patient, ascvd_result, calculated_values = calculate_patient_values(
            patient=context.patient,
            medications=context.medications,
            patient_for_calculators=context.patient_for_calculators,
            ascvd_result=context.ascvd_result,
        )
        trace.append("calculate")

        knowledge_bundles = resolve_knowledge(
            medications=context.medications,
            label_sections_cache=context.label_sections_cache,
        )
        trace.append("resolve_knowledge")

        allergy_findings, allergy_report = run_allergy_stage(
            patient=context.patient,
            medications=context.medications,
            dailymed_cache=context.dailymed_cache,
            label_sections_cache=context.label_sections_cache,
        )
        trace.append("allergy")

        lactation_guidance_findings: list = []
        if should_run_lactation_stage(context.patient):
            lactation_guidance_findings, lactation_report = run_lactation_guidance_stage(
                patient=context.patient,
                medications=context.medications,
                dailymed_cache=context.dailymed_cache,
                label_sections_cache=context.label_sections_cache,
            )
        else:
            lactation_report = dict(EMPTY_LACTATION_REPORT)
        trace.append("lactation_guidance")

        duplicate_therapy_report = run_duplicate_therapy_stage(
            medications=context.medications,
        )
        trace.append("duplicate_therapy")

        contraindication_findings, contraindication_report = run_contraindication_stage(
            patient=context.patient,
            medications=context.medications,
            dailymed_cache=context.dailymed_cache,
            label_sections_cache=context.label_sections_cache,
        )
        trace.append("contraindication")

        interaction_findings, interaction_report = run_interaction_stage(
            medications=context.medications,
        )
        trace.append("interaction")

        renal_dose_findings, renal_dose_report = run_renal_dosing_stage(
            patient=context.patient,
            medications=context.medications,
        )
        trace.append("renal_dosing")

        hepatic_dose_findings, hepatic_dose_report, hepatic_override_report = run_hepatic_dosing_stage(
            patient=context.patient,
            medications=context.medications,
        )
        trace.append("hepatic_dosing")

        pregnancy_dose_findings: list = []
        if should_run_pregnancy_dosing_stage(context.patient):
            pregnancy_dose_findings, pregnancy_dose_adjustment_report = run_pregnancy_dosing_stage(
                patient=context.patient,
                medications=context.medications,
            )
        else:
            pregnancy_dose_adjustment_report = dict(EMPTY_PREGNANCY_DOSE_REPORT)
        trace.append("pregnancy_dosing")

        reproductive_safety_findings: list = []
        if should_run_reproductive_safety_stage(context.patient):
            reproductive_safety_findings, reproductive_safety_report = run_reproductive_safety_stage(
                patient=context.patient,
                medications=context.medications,
                dailymed_cache=context.dailymed_cache,
                label_sections_cache=context.label_sections_cache,
            )
        else:
            reproductive_safety_report = dict(EMPTY_REPRODUCTIVE_SAFETY_REPORT)
        trace.append("reproductive_safety")

        geriatric_safety_findings: list = []
        if should_run_geriatric_stage(context.patient_for_calculators or context.patient):
            geriatric_safety_findings, geriatric_safety_report = run_geriatric_safety_stage(
                patient=context.patient_for_calculators or context.patient,
                medications=context.medications,
                dose_adjustment_report=context.dose_adjustment_report,
                risk_calculators=context.risk_calculators,
            )
        else:
            geriatric_safety_report = dict(EMPTY_GERIATRIC_SAFETY_REPORT)
        trace.append("geriatric_safety")

        upstream_deprescribing_findings = [
            *interaction_findings,
            *contraindication_findings,
            *renal_dose_findings,
            *hepatic_dose_findings,
            *pregnancy_dose_findings,
            *reproductive_safety_findings,
            *lactation_guidance_findings,
            *geriatric_safety_findings,
        ]
        deprescribing_findings, deprescribing_report = run_deprescribing_stage(
            patient=context.patient,
            medications=context.medications,
            upstream_findings=upstream_deprescribing_findings,
            duplicate_therapy_report=duplicate_therapy_report,
            risk_calculators=context.risk_calculators,
        )
        trace.append("deprescribing")

        guideline_gaps_findings, guideline_gaps_report = run_guideline_gaps_stage(
            patient=context.patient_for_calculators or context.patient,
            medications=context.medications,
            active_routes=context.active_routes,
            risk_calculators=context.risk_calculators,
        )
        trace.append("guideline_gaps")

        substance_related_risk_findings, substance_related_risk_report = run_substance_related_risk_stage(
            patient=context.patient_for_calculators or context.patient,
            medications=context.medications,
            risk_calculators=context.risk_calculators,
        )
        trace.append("substance_related_risk")

        match_result = match_workflows(
            patient=context.patient,
            medications=context.medications,
            knowledge_bundles=knowledge_bundles,
            risk_calculators=context.risk_calculators,
        )
        generic_findings = compare_workflows(match_result)
        trace.append("match")
        trace.append("compare")

        legacy_output = self._legacy_adapter.produce_findings(legacy_bundle)

        merged = merge_findings(
            legacy_findings=legacy_output.legacy_findings,
            governed_findings=legacy_output.governed_findings,
            generic_findings=generic_findings,
            allergy_findings=allergy_findings,
            lactation_guidance_findings=lactation_guidance_findings,
            contraindication_findings=contraindication_findings,
            interaction_findings=interaction_findings,
            renal_dose_findings=renal_dose_findings,
            hepatic_dose_findings=hepatic_dose_findings,
            pregnancy_dose_findings=pregnancy_dose_findings,
            reproductive_safety_findings=reproductive_safety_findings,
            geriatric_safety_findings=geriatric_safety_findings,
            deprescribing_findings=deprescribing_findings,
            guideline_gaps_findings=guideline_gaps_findings,
            substance_related_risk_findings=substance_related_risk_findings,
        )
        trace.append("merge")

        inferred, reasoning_graph = infer_findings(
            findings=merged,
            patient_facts=patient_facts,
            medications=context.medications,
            reasoning_graph=None,
        )
        trace.append("infer")

        clinical_recommendations, clinical_recommendations_report = run_clinical_recommendations_stage(
            findings=inferred,
            patient=context.patient,
            medications=context.medications,
            lactation_report=lactation_report,
        )
        trace.append("clinical_recommendations")
        apply_recommendations_to_findings(inferred, clinical_recommendations)

        return ClinicalIntelligenceResult(
            findings=inferred,
            patient_facts=patient_facts,
            calculated_values={
                **calculated_values,
                "patient_for_calculators": calculators_patient,
                "ascvd_result": ascvd_result,
                "risk_calculators": calculated_values.get("risk_calculators"),
            },
            knowledge_bundles=knowledge_bundles,
            reasoning_graph=reasoning_graph or ReasoningGraph.build(nodes=[], edges=[]),
            governed_slice_parity=legacy_output.governed_slice_parity,
            stage_trace=trace,
            allergy_report=allergy_report or findings_to_allergy_report(allergy_findings),
            lactation_report=lactation_report,
            duplicate_therapy_report=duplicate_therapy_report,
            contraindication_report=contraindication_report,
            interaction_report=interaction_report,
            renal_dose_report=renal_dose_report,
            hepatic_dose_report=hepatic_dose_report,
            hepatic_override_report=hepatic_override_report,
            pregnancy_dose_adjustment_report=pregnancy_dose_adjustment_report,
            reproductive_safety_report=reproductive_safety_report,
            geriatric_safety_report=geriatric_safety_report,
            deprescribing_report=deprescribing_report,
            guideline_gaps_report=guideline_gaps_report,
            substance_related_risk_report=substance_related_risk_report or dict(EMPTY_SUBSTANCE_RELATED_RISK_REPORT),
            clinical_recommendations=clinical_recommendations,
            clinical_recommendations_report=clinical_recommendations_report,
        )
