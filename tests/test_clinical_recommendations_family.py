"""Family #13 clinical recommendations producer and pipeline wiring."""

from unittest.mock import patch

from backend.services.intelligence.families.clinical_recommendations import evaluate_clinical_recommendations
from backend.services.intelligence.families.guideline_gaps import evaluate_guideline_gaps_findings
from backend.services.intelligence.pipeline import ClinicalIntelligencePipeline
from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.recommendations.apply import apply_recommendations_to_report_findings
from tests.test_guideline_gaps_parity import _demo_meds


def test_family13_produces_guideline_recommendations_with_provenance():
    conditions = ["Atrial fibrillation (persistent)", "Heart failure with reduced ejection fraction"]
    patient = {
        "age": 76,
        "sex": "female",
        "conditions": conditions,
        "labs": {"egfr": 42},
        "vitals": {"systolic_bp": 142},
    }
    routes = resolve_active_routes(conditions, patient)
    with patch(
        "backend.services.clinical.guideline_gaps_production.retrieve_for_patient",
        return_value={"guideline_evidence": [], "routes": routes, "routing_mode": "condition_routed"},
    ):
        findings, ci_report = evaluate_guideline_gaps_findings(
            patient=patient,
            medications=_demo_meds(),
            active_routes=routes,
            risk_calculators={"cha2ds2_vasc": {"score": 3}},
        )

    recommendations, report = evaluate_clinical_recommendations(
        findings=findings,
        patient=patient,
        medications=_demo_meds(),
    )
    apply_recommendations_to_report_findings(ci_report, recommendations)

    assert report["recommendation_count"] >= 2
    assert all(item["provenance"] for item in report["recommendations"])
    triple = next(item for item in ci_report["findings"] if item["rule_id"] == "af_triple_antithrombotic")
    assert triple.get("therapeutic_alternatives")
    hf = next(item for item in ci_report["findings"] if item["rule_id"] == "hf_missing_sglt2i")
    assert any("dapagliflozin" in alt["alternative"] for alt in hf["therapeutic_alternatives"])


def test_pipeline_includes_clinical_recommendations_stage():
    source = ClinicalIntelligencePipeline.run.__code__.co_consts
    # trace.append("clinical_recommendations") must exist in pipeline source
    import inspect
    pipeline_source = inspect.getsource(ClinicalIntelligencePipeline.run)
    assert 'trace.append("clinical_recommendations")' in pipeline_source
