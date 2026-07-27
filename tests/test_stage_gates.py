"""Tests for Clinical Intelligence stage gating."""

from backend.services.intelligence.stage_gates import (
    should_run_geriatric_stage,
    should_run_lactation_stage,
    should_run_pregnancy_dosing_stage,
    should_run_reproductive_safety_stage,
)


def test_lactation_skipped_for_male_patient():
    patient = {"sex": "male", "age": 35, "breastfeeding": None}
    assert should_run_lactation_stage(patient) is False


def test_lactation_runs_when_status_unknown():
    patient = {"sex": "female", "age": 32, "breastfeeding": None}
    assert should_run_lactation_stage(patient) is True


def test_lactation_skipped_when_not_breastfeeding():
    patient = {"sex": "female", "age": 32, "breastfeeding": False}
    assert should_run_lactation_stage(patient) is False


def test_pregnancy_dosing_skipped_when_not_pregnant():
    patient = {"sex": "female", "age": 32, "pregnant": False}
    assert should_run_pregnancy_dosing_stage(patient) is False


def test_pregnancy_dosing_runs_when_pregnancy_unknown():
    patient = {"sex": "female", "age": 32, "pregnant": None}
    assert should_run_pregnancy_dosing_stage(patient) is True


def test_reproductive_safety_applies_for_childbearing_age_female():
    patient = {"sex": "female", "age": 32}
    assert should_run_reproductive_safety_stage(patient) is True


def test_reproductive_safety_skipped_for_male():
    patient = {"sex": "male", "age": 45}
    assert should_run_reproductive_safety_stage(patient) is False


def test_reproductive_safety_skipped_for_older_female():
    patient = {"sex": "female", "age": 80}
    assert should_run_reproductive_safety_stage(patient) is False


def test_geriatric_stage_requires_eligible_age():
    assert should_run_geriatric_stage({"age": 72}) is True
    assert should_run_geriatric_stage({"age": 55}) is False
    assert should_run_geriatric_stage({}) is False
