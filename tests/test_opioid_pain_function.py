"""Tests for Pain & Function longitudinal tracking in Opioid Safety Trajectory."""

from __future__ import annotations

import json

import pytest

from backend.services.knowledge.substance_related_risk.opioid_trajectory.engine import (
    assess_opioid_safety_trajectory,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.ml_features import (
    OPIOID_ML_FEATURE_VERSION,
    OPIOID_ML_FEATURE_VERSION_V2,
    build_ml_feature_snapshot_v1,
    build_ml_feature_snapshot_v2,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.pain_function import (
    build_combined_pattern,
    build_pain_function_features,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.store import (
    OpioidTrajectoryStore,
    init_opioid_trajectory_db,
)


@pytest.fixture()
def ost_db(tmp_path, monkeypatch):
    db_path = tmp_path / "opioid_trajectory_pf_test.db"
    monkeypatch.setenv("OPENRX_OPIOID_TRAJECTORY_DB", str(db_path))
    import backend.services.knowledge.substance_related_risk.opioid_trajectory.store as store_mod

    store_mod._default_store = None
    init_opioid_trajectory_db()
    return db_path


def _obs(date: str, **extra):
    payload = {
        "observation_date": date,
        "opioid_medications": [{"name": "oxycodone"}],
        "benzodiazepine_medications": [],
    }
    payload.update(extra)
    return payload


def test_missing_pain_function_benefit_stay_unknown():
    pf = build_pain_function_features(
        patient_id="p-miss",
        as_of_date="2026-08-01",
        observations=[_obs("2026-07-01"), _obs("2026-08-01")],
    )
    assert pf.pain_score_current is None
    assert pf.pain_trend in {"unavailable", "insufficient_history"}
    assert pf.functional_status_current is None
    assert pf.functional_trend in {"unavailable", "insufficient_history"}
    assert pf.functional_improvement is None
    assert pf.treatment_benefit_status == "unknown"
    assert "pain_score" in pf.missing
    assert "functional_status" in pf.missing


def test_pain_trends():
    improving = build_pain_function_features(
        patient_id="p",
        as_of_date="2026-08-01",
        observations=[_obs("2026-07-01", pain_score=8), _obs("2026-08-01", pain_score=5)],
    )
    assert improving.pain_trend == "improving"
    stable = build_pain_function_features(
        patient_id="p",
        as_of_date="2026-08-01",
        observations=[_obs("2026-07-01", pain_score=7), _obs("2026-08-01", pain_score=7)],
    )
    assert stable.pain_trend == "stable"
    worsening = build_pain_function_features(
        patient_id="p",
        as_of_date="2026-08-01",
        observations=[_obs("2026-07-01", pain_score=5), _obs("2026-08-01", pain_score=8)],
    )
    assert worsening.pain_trend == "worsening"
    insufficient = build_pain_function_features(
        patient_id="p",
        as_of_date="2026-08-01",
        observations=[_obs("2026-08-01", pain_score=6)],
    )
    assert insufficient.pain_trend == "insufficient_history"


def test_function_trends():
    improving = build_pain_function_features(
        patient_id="p",
        as_of_date="2026-08-01",
        observations=[
            _obs("2026-07-01", functional_status="limited"),
            _obs("2026-08-01", functional_status="improving"),
        ],
    )
    assert improving.functional_trend == "improving"
    stable = build_pain_function_features(
        patient_id="p",
        as_of_date="2026-08-01",
        observations=[
            _obs("2026-07-01", functional_status="limited"),
            _obs("2026-08-01", functional_status="limited"),
        ],
    )
    assert stable.functional_trend == "stable"
    worsening = build_pain_function_features(
        patient_id="p",
        as_of_date="2026-08-01",
        observations=[
            _obs("2026-07-01", functional_status="improving"),
            _obs("2026-08-01", functional_status="worsening"),
        ],
    )
    assert worsening.functional_trend == "worsening"


def test_combined_patterns_wording_respects_unknown_function():
    full = build_combined_pattern(
        opioid_exposure_direction="increasing",
        pain_trend="stable",
        functional_trend="stable",
    )
    assert "pain and functional status" in full["clinician_wording"]

    partial = build_combined_pattern(
        opioid_exposure_direction="increasing",
        pain_trend="stable",
        functional_trend="unavailable",
    )
    assert "Functional-response data are unavailable" in partial["clinician_wording"]
    assert "functional status have not" not in partial["clinician_wording"]

    improving = build_combined_pattern(
        opioid_exposure_direction="increasing",
        pain_trend="improving",
        functional_trend="improving",
    )
    assert "appear to be improving" in improving["clinician_wording"]


def test_partial_data_does_not_claim_function_lack():
    result = assess_opioid_safety_trajectory(
        patient_id="p-partial",
        as_of_date="2026-08-01",
        observations=[
            _obs("2026-05-01", pain_score=7),
            _obs("2026-06-01", pain_score=7),
            _obs("2026-08-01", pain_score=7),
        ],
        opioid_active_hint=True,
    )
    factors = {f["factor_id"] for f in result["assessment"]["contributing_factors"]}
    assert "persistent_pain_despite_therapy" in factors
    assert "lack_of_documented_functional_improvement" not in factors
    wording = ((result.get("pain_function") or {}).get("combined_pattern") or {}).get(
        "clinician_wording"
    ) or ""
    assert "Functional-response data are unavailable" in wording


def test_leakage_future_pain_function_events():
    mixed = [
        _obs("2026-05-01", pain_score=4, functional_status="limited"),
        {
            "observation_date": "2026-07-01",
            "opioid_medications": [{"name": "oxycodone"}],
            "pain_score": 9,
            "functional_status": "worsening",
            "treatment_benefit_status": "worsening",
            "physical_therapy": True,
            "procedures": ["injection"],
            "specialist_involvement": ["orthopedics"],
            "functional_goal": "return to work",
            "functional_goal_status": "not_achieved",
        },
    ]
    snap = build_ml_feature_snapshot_v2(
        patient_id="p-leak-pf",
        prediction_date="2026-06-01",
        observations=mixed,
        opioid_active_hint=True,
    )
    assert snap.pain_score_current == 4.0
    assert snap.pain_trend in {"insufficient_history", "unavailable"}
    assert snap.functional_status == "limited"
    assert snap.physical_therapy_present is not True
    assert snap.procedure_history_present is not True
    assert snap.specialist_involvement_present is not True
    assert snap.feature_version == OPIOID_ML_FEATURE_VERSION_V2
    # V1 remains available and unchanged version string.
    v1 = build_ml_feature_snapshot_v1(
        patient_id="p-leak-pf",
        prediction_date="2026-06-01",
        observations=mixed,
        opioid_active_hint=True,
    )
    assert v1.feature_version == OPIOID_ML_FEATURE_VERSION


def test_pain_function_persists(ost_db):
    result = assess_opioid_safety_trajectory(
        patient_id="patient-pf-1",
        as_of_date="2026-08-01",
        observations=[
            _obs("2026-05-01", pain_score=8, functional_status="limited"),
            _obs("2026-06-01", pain_score=7, functional_status="some_improvement"),
            _obs(
                "2026-08-01",
                pain_score=7,
                functional_status="unchanged",
                treatment_benefit_status="no_documented_improvement",
                functional_goal="walk 20 minutes",
                functional_goal_status="not_achieved",
            ),
        ],
        opioid_active_hint=True,
        persist=True,
    )
    assert result["persistence"]["created"] is True
    store = OpioidTrajectoryStore()
    pf_rows = store.list_pain_function_snapshots("patient-pf-1")
    assert len(pf_rows) == 1
    snap = pf_rows[0]["snapshot"]
    assert snap["pain_trend"] in {"stable", "improving", "worsening"}
    assert snap["functional_goal"] == "walk 20 minutes"


def test_patient_language_mentions_pain_and_activities():
    result = assess_opioid_safety_trajectory(
        patient_id="p-ui",
        as_of_date="2026-08-01",
        observations=[
            _obs("2026-07-01", pain_score=7, functional_status="limited"),
            _obs("2026-08-01", pain_score=7, functional_status="limited"),
        ],
        opioid_active_hint=True,
    )
    text = json.dumps(result["assessment"]["patient_presentation"]).lower()
    assert "pain" in text and "daily activities" in text
    assert "addict" not in text
    assert "%" not in text


def test_clinician_panel_source_includes_pain_trend():
    from pathlib import Path

    src = (
        Path(__file__).resolve().parents[1]
        / "frontend/src/components/substance/ClinicianOpioidSafetyTrajectoryPanel.jsx"
    ).read_text()
    assert "Pain trend (descriptive)" in src
    assert "Combined pattern" in src
