from unittest.mock import patch

import pytest

from backend.pipeline.orchestrator import (
    NoMedicationsFound,
    PipelineInputError,
    execute_pipeline,
    run_pipeline,
)


def test_run_pipeline_requires_single_input_source():
    with pytest.raises(ValueError):
        run_pipeline()
    with pytest.raises(ValueError):
        run_pipeline(file_path="a.txt", input_result={"medications": []})


def test_run_pipeline_raises_when_no_medications():
    with pytest.raises(NoMedicationsFound):
        run_pipeline(input_result={"medications": [], "patient": {}})


@patch("backend.pipeline.orchestrator.ensure_costplus_products")
@patch("backend.pipeline.orchestrator.build_clinical_report")
@patch("backend.pipeline.orchestrator.build_cost_report")
@patch("backend.pipeline.orchestrator.normalize_medications")
def test_run_pipeline_merges_reports(
    mock_normalize,
    mock_cost,
    mock_clinical,
    _mock_costplus,
):
    mock_normalize.return_value = {"medications": [{"status": "found", "generic_name": "metformin"}]}
    mock_cost.return_value = {"total_monthly": 10}
    mock_clinical.return_value = {
        "clinical_report": [{"status": "success"}],
        "interaction_report": {"interactions": []},
        "duplicate_therapy_report": {"duplicates": []},
        "allergy_report": {"conflicts": []},
        "contraindication_report": {"issues": []},
        "guideline_report": {"status": "not_enabled", "findings": []},
        "safety_issue_report": {"issues": []},
        "medication_safety_report": {"medications": []},
        "clinical_evidence_detail": [],
        "dose_adjustment_report": {},
        "formulary_report": {},
        "combination_report": {},
        "pill_burden_report": {},
        "optimization_report": {},
        "executive_summary": {"immediate_action_refs": []},
        "lab_assessment": {"missing_labs": [], "documented_labs": []},
    }

    result = run_pipeline(
        input_result={
            "medications": [{"name": "metformin"}],
            "patient": {"allergies": []},
            "extraction_method": "regex",
            "raw_text_length": 12,
        }
    )

    assert result["patient"]["allergies"] == []
    assert result["input_metadata"]["extraction_method"] == "regex"
    assert result["cost_report"]["total_monthly"] == 10
    assert result["interaction_report"] == {"interactions": []}
    assert result["clinical_report"] == [{"status": "success"}]
    assert "medication_safety_summary" not in result


@patch("backend.pipeline.orchestrator.reset_request_evidence")
@patch("backend.pipeline.orchestrator.begin_request_evidence")
@patch("backend.pipeline.orchestrator.run_pipeline")
def test_execute_pipeline_wraps_evidence_context(mock_run, mock_begin, mock_reset):
    mock_run.return_value = {"medications": []}

    result = execute_pipeline(input_result={"medications": [{"name": "x"}], "patient": {}})

    mock_begin.assert_called_once()
    mock_reset.assert_called_once()
    assert result == {"medications": []}


@patch("backend.pipeline.orchestrator.process_input", side_effect=FileNotFoundError("missing"))
def test_run_pipeline_wraps_input_errors(_mock_input):
    with pytest.raises(PipelineInputError, match="missing"):
        run_pipeline(file_path="missing.txt")
