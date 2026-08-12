"""
Pipeline orchestration — shared entry point for CLI (run.py) and API routes.

Stages:
  1. Input extraction (file → medications + patient context)
  2. RxNorm normalization
  3. Cost Plus catalog refresh
  4. Clinical + cost reports
"""

from __future__ import annotations

from backend.services.reports.generator import build_clinical_report
from backend.services.optimization.cost import build_cost_report
from backend.services.optimization.costplus_loader import ensure_costplus_products
from backend.services.dosing.patient_labs import enrich_patient_labs
from backend.pipeline.workflow import process_input
from backend.services.normalization.rxnorm import normalize_medications
from backend.services.reports.public_view import strip_developer_fields
from backend.pipeline.cache import begin_request_evidence, reset_request_evidence


class PipelineInputError(Exception):
    """Raised when input extraction fails (missing file, invalid format)."""


class NoMedicationsFound(Exception):
    """Raised when input parses successfully but contains no medication candidates."""


def run_pipeline(
    *,
    file_path: str | None = None,
    input_result: dict | None = None,
    prior_recommendation_registry: dict | None = None,
    visit_date: str | None = None,
) -> dict:
    """
    Run the full OpenRx pipeline and return the merged JSON payload.

    Provide exactly one of ``file_path`` or ``input_result`` (output of
    ``process_input()``).
    """
    if file_path is None and input_result is None:
        raise ValueError("Provide file_path or input_result")
    if file_path is not None and input_result is not None:
        raise ValueError("Provide only one of file_path or input_result")

    if file_path is not None:
        try:
            input_result = process_input(file_path)
        except (FileNotFoundError, ValueError) as exc:
            raise PipelineInputError(str(exc)) from exc

    assert input_result is not None

    medications = input_result.get("medications", [])
    if not medications:
        raise NoMedicationsFound("No medications found in input")

    patient = enrich_patient_labs(input_result.get("patient", {}))

    result = normalize_medications(medications)
    result["patient"] = patient
    result["input_metadata"] = {
        "extraction_method": input_result.get("extraction_method"),
        "raw_text_length": input_result.get("raw_text_length"),
    }

    ensure_costplus_products()

    cost_report = build_cost_report(result)
    clinical_report = build_clinical_report(
        result,
        patient=patient,
        cost_report=cost_report,
        prior_recommendation_registry=prior_recommendation_registry,
        visit_date=visit_date,
    )
    _attach_reports(result, clinical_report, cost_report)
    return strip_developer_fields(result)


def execute_pipeline(
    *,
    file_path: str | None = None,
    input_result: dict | None = None,
    prior_recommendation_registry: dict | None = None,
    visit_date: str | None = None,
) -> dict:
    """Run the pipeline inside a request-scoped evidence context."""
    begin_request_evidence()
    try:
        return run_pipeline(
            file_path=file_path,
            input_result=input_result,
            prior_recommendation_registry=prior_recommendation_registry,
            visit_date=visit_date,
        )
    finally:
        reset_request_evidence()


def _attach_reports(result: dict, clinical_report: dict, cost_report: dict) -> None:
    result["clinical_report"] = clinical_report["clinical_report"]
    result["interaction_report"] = clinical_report["interaction_report"]
    result["duplicate_therapy_report"] = clinical_report["duplicate_therapy_report"]
    result["allergy_report"] = clinical_report["allergy_report"]
    result["contraindication_report"] = clinical_report["contraindication_report"]
    result["lactation_report"] = clinical_report.get("lactation_report") or {}
    result["pregnancy_report"] = clinical_report.get("pregnancy_report") or clinical_report.get("pregnancy_dose_report") or {}
    result["pregnancy_dose_report"] = clinical_report.get("pregnancy_dose_report") or result["pregnancy_report"]
    result["lactation_safety_count"] = clinical_report.get("lactation_safety_count", 0)
    result["pregnancy_safety_count"] = clinical_report.get("pregnancy_safety_count", 0)
    result["hepatic_dose_count"] = clinical_report.get("hepatic_dose_count", 0)
    result["deprescribing_finding_count"] = clinical_report.get("deprescribing_finding_count", 0)
    result["guideline_optimizer_finding_count"] = clinical_report.get("guideline_optimizer_finding_count", 0)
    result["deprescribing_report"] = clinical_report.get("deprescribing_report") or {}
    result["geriatric_safety_report"] = clinical_report.get("geriatric_safety_report") or {}
    result["geriatric_safety_finding_count"] = clinical_report.get(
        "geriatric_safety_finding_count", 0
    )
    result["substance_related_risk_report"] = (
        clinical_report.get("substance_related_risk_report") or {}
    )
    result["substance_related_risk_finding_count"] = clinical_report.get(
        "substance_related_risk_finding_count", 0
    )
    result["findings_catalog"] = clinical_report.get("findings_catalog") or {}
    result["guideline_report"] = clinical_report["guideline_report"]
    result["safety_issue_report"] = clinical_report["safety_issue_report"]
    result["medication_safety_report"] = clinical_report["medication_safety_report"]
    result["clinical_evidence_detail"] = clinical_report["clinical_evidence_detail"]
    result["dose_adjustment_report"] = clinical_report["dose_adjustment_report"]
    result["formulary_report"] = clinical_report["formulary_report"]
    result["combination_report"] = clinical_report["combination_report"]
    result["pill_burden_report"] = clinical_report["pill_burden_report"]
    result["optimization_report"] = clinical_report["optimization_report"]
    result["cost_optimization_report"] = clinical_report.get("cost_optimization_report") or {}
    result["score_simulations"] = clinical_report.get("score_simulations") or []
    result["optimization_projection"] = clinical_report.get("optimization_projection") or {}
    result["optimization_impact_dashboard"] = clinical_report.get("optimization_impact_dashboard") or {}
    result["recommended_regimen"] = clinical_report.get("recommended_regimen") or {}
    result["monitoring_care_plan"] = clinical_report.get("monitoring_care_plan") or {}
    result["preventive_care_report"] = clinical_report.get("preventive_care_report") or {}
    result["expected_clinical_outcomes"] = clinical_report.get("expected_clinical_outcomes") or {}
    result["action_dashboard"] = clinical_report.get("action_dashboard") or {}
    result["recommendation_registry"] = clinical_report.get("recommendation_registry") or {}
    result["clinical_payload"] = clinical_report.get("clinical_payload") or {}
    result["shared_decision_making_report"] = clinical_report.get("shared_decision_making_report") or {}
    result["deprescribing_detail_report"] = clinical_report.get("deprescribing_detail_report") or {}
    result["patient_report"] = clinical_report.get("patient_report") or {}
    result["medication_optimization_plan"] = clinical_report.get("medication_optimization_plan") or {}
    result["executive_summary"] = clinical_report["executive_summary"]
    result["lab_assessment"] = clinical_report["lab_assessment"]
    result["optimization_pathways"] = clinical_report.get("optimization_pathways") or {}
    result["validation_benchmark"] = clinical_report.get("validation_benchmark") or {}
    result["cost_report"] = cost_report
