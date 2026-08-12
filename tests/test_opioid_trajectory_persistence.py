"""Persistence, leakage, ML snapshot, and research-export tests for OST."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from backend.services.knowledge.substance_related_risk.opioid_trajectory.engine import (
    assess_opioid_safety_trajectory,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.history import (
    get_opioid_trajectory_history,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.ml_features import (
    OPIOID_ML_FEATURE_VERSION,
    build_ml_feature_snapshot_v1,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.outcomes import (
    PredictionTarget,
    create_outcome_label,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.research_export import (
    build_opioid_prediction_dataset,
    export_opioid_prediction_dataset,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.store import (
    OpioidTrajectoryStore,
    init_opioid_trajectory_db,
)
from backend.services.knowledge.substance_related_risk.opioid_trajectory.windows import (
    assert_no_future_leakage,
    filter_observations_for_prediction,
)


@pytest.fixture()
def ost_db(tmp_path, monkeypatch):
    db_path = tmp_path / "opioid_trajectory_test.db"
    monkeypatch.setenv("OPENRX_OPIOID_TRAJECTORY_DB", str(db_path))
    # Reset cached store singleton if present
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


def test_assessment_persists_and_is_not_overwritten(ost_db):
    first = assess_opioid_safety_trajectory(
        patient_id="patient-persist-1",
        as_of_date="2026-07-01",
        observations=[_obs("2026-06-01"), _obs("2026-07-01")],
        opioid_active_hint=True,
        persist=True,
        load_persisted_history=True,
    )
    assert first["persistence"]["created"] is True
    record_id = first["persistence"]["record_id"]

    second = assess_opioid_safety_trajectory(
        patient_id="patient-persist-1",
        as_of_date="2026-07-01",
        observations=[_obs("2026-06-01"), _obs("2026-07-01")],
        opioid_active_hint=True,
        persist=True,
        load_persisted_history=True,
    )
    assert second["persistence"]["created"] is False
    assert second["persistence"]["record_id"] == record_id

    history = get_opioid_trajectory_history("patient-persist-1")
    assert history["count"] == 1
    assert history["assessments"][0]["rule_version"]


def test_multiple_assessments_chronological_versions_preserved(ost_db):
    assess_opioid_safety_trajectory(
        patient_id="patient-persist-2",
        as_of_date="2026-06-01",
        observations=[_obs("2026-05-01"), _obs("2026-06-01")],
        opioid_active_hint=True,
        persist=True,
        load_persisted_history=True,
    )
    assess_opioid_safety_trajectory(
        patient_id="patient-persist-2",
        as_of_date="2026-08-01",
        observations=[
            _obs("2026-05-01"),
            _obs("2026-06-01"),
            _obs("2026-08-01", benzodiazepine_medications=[{"name": "lorazepam"}]),
        ],
        opioid_active_hint=True,
        benzo_active_hint=True,
        persist=True,
        load_persisted_history=True,
    )
    history = get_opioid_trajectory_history("patient-persist-2")
    assert history["count"] == 2
    assert history["insufficient_longitudinal_history"] is False
    dates = [item["assessment_date"] for item in history["assessments"]]
    assert dates == ["2026-06-01", "2026-08-01"]
    assert history["assessments"][0]["trajectory"] == "stable"
    assert history["assessments"][1]["trajectory"] in {"emerging_concern", "increasing_risk"}
    assert history["assessments"][0]["feature_version"]
    assert history["assessments"][1]["rule_version"]


def test_ml_feature_snapshot_version_and_window(ost_db):
    snapshot = build_ml_feature_snapshot_v1(
        patient_id="patient-ml-1",
        prediction_date="2026-08-12",
        observations=[
            _obs("2026-01-01"),
            _obs("2026-06-01"),
            _obs("2026-08-12"),
            _obs("2026-09-01"),  # future — must be excluded
        ],
        opioid_active_hint=True,
        observation_window_days=365,
    )
    assert snapshot.feature_version == OPIOID_ML_FEATURE_VERSION
    assert snapshot.prediction_date == "2026-08-12"
    assert snapshot.observation_end == "2026-08-12"
    assert snapshot.observation_start == "2025-08-13"
    assert snapshot.current_mme is None
    assert snapshot.mme_status == "unavailable"
    assert snapshot.opioid_prescriber_count_90d is None
    assert snapshot.leakage_filter_applied is True


def test_leakage_future_overdose_excluded():
    observations = [
        _obs("2026-05-01"),
        {
            "observation_date": "2026-07-01",
            "opioid_medications": [{"name": "oxycodone"}],
            "prior_overdose": True,
        },
    ]
    filtered = filter_observations_for_prediction(
        observations,
        prediction_date="2026-06-01",
        observation_start="2025-06-01",
    )
    assert all(item["observation_date"] <= "2026-06-01" for item in filtered)
    assert not any(item.get("prior_overdose") for item in filtered)

    snap = build_ml_feature_snapshot_v1(
        patient_id="patient-leak-1",
        prediction_date="2026-06-01",
        observations=observations,
        opioid_active_hint=True,
    )
    assert snap.prior_overdose is not True


def test_leakage_future_medication_screening_oud_pain():
    mixed = [
        _obs("2026-05-01", pain_score=4),
        {
            "observation_date": "2026-07-15",
            "opioid_medications": [{"name": "fentanyl"}],
            "benzodiazepine_medications": [{"name": "lorazepam"}],
            "prior_oud": True,
            "taps_status": "completed",
            "pain_score": 9,
        },
    ]
    snap = build_ml_feature_snapshot_v1(
        patient_id="patient-leak-2",
        prediction_date="2026-06-01",
        observations=mixed,
        opioid_active_hint=True,
    )
    assert snap.benzodiazepine_overlap_active is not True
    assert snap.prior_oud is not True
    assert snap.pain_score_current == 4.0
    with pytest.raises(ValueError, match="future_data_leakage"):
        assert_no_future_leakage(mixed, prediction_date="2026-06-01")


def test_outcome_schema_rejects_heuristic_labels():
    target = PredictionTarget(outcome="incident_oud", horizon_days=180)
    with pytest.raises(ValueError, match="forbidden_heuristic"):
        create_outcome_label(
            patient_id="patient-label-1",
            prediction_date="2026-06-01",
            target=target,
            outcome_occurred=True,
            outcome_date="2026-08-01",
            label_source="inferred_from_opioid_prescription",
        )
    label = create_outcome_label(
        patient_id="patient-label-1",
        prediction_date="2026-06-01",
        target=target,
        outcome_occurred=None,
        outcome_date=None,
        label_source="chart_reviewed_validated_definition_v1",
        validation_status="research_proposal",
    )
    assert label.outcome_occurred is None


def test_research_dataset_unlabeled_and_export(ost_db, tmp_path):
    assess_opioid_safety_trajectory(
        patient_id="patient-research-1",
        as_of_date="2026-08-01",
        observations=[_obs("2026-07-01"), _obs("2026-08-01")],
        opioid_active_hint=True,
        persist=True,
    )
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.ml_features import (
        OPIOID_ML_FEATURE_VERSION_V2,
    )

    dataset = build_opioid_prediction_dataset(
        target="incident_oud",
        horizon_days=180,
        feature_version=OPIOID_ML_FEATURE_VERSION_V2,
    )
    assert dataset["row_count"] >= 1
    assert dataset["unlabeled_row_count"] >= 1
    assert all(row.get("outcome_occurred") is None for row in dataset["rows"])
    assert all("patient_id" not in row for row in dataset["rows"])
    assert all(row.get("research_subject_key") for row in dataset["rows"])

    out = tmp_path / "ost_features.jsonl"
    meta = export_opioid_prediction_dataset(
        out, fmt="jsonl", feature_version=OPIOID_ML_FEATURE_VERSION_V2
    )
    assert meta["row_count"] >= 1
    assert out.exists()
    line = out.read_text(encoding="utf-8").strip().splitlines()[0]
    parsed = json.loads(line)
    assert "research_subject_key" in parsed
    assert "patient_id" not in parsed

    csv_path = tmp_path / "ost_features.csv"
    export_opioid_prediction_dataset(
        csv_path, fmt="csv", feature_version=OPIOID_ML_FEATURE_VERSION_V2
    )
    assert csv_path.exists()

    with pytest.raises(ValueError, match="parquet_not_supported"):
        export_opioid_prediction_dataset(tmp_path / "x.parquet", fmt="parquet")


def test_history_single_assessment_insufficient(ost_db):
    assess_opioid_safety_trajectory(
        patient_id="patient-hist-1",
        as_of_date="2026-08-01",
        observations=[_obs("2026-07-01"), _obs("2026-08-01")],
        opioid_active_hint=True,
        persist=True,
    )
    history = get_opioid_trajectory_history("patient-hist-1")
    assert history["count"] == 1
    assert history["insufficient_longitudinal_history"] is True


def test_mme_remains_unavailable_in_persisted_snapshot(ost_db):
    result = assess_opioid_safety_trajectory(
        patient_id="patient-mme-1",
        as_of_date="2026-08-01",
        observations=[_obs("2026-07-01"), _obs("2026-08-01")],
        opioid_active_hint=True,
        persist=True,
    )
    assert result["ml_feature_snapshot"]["mme_status"] == "unavailable"
    store = OpioidTrajectoryStore()
    from backend.services.knowledge.substance_related_risk.opioid_trajectory.ml_features import (
        OPIOID_ML_FEATURE_VERSION_V2,
    )

    snaps = store.list_ml_snapshots(
        feature_version=OPIOID_ML_FEATURE_VERSION_V2, patient_id="patient-mme-1"
    )
    assert snaps
    assert snaps[0]["features"]["current_mme"] is None
    assert snaps[0]["features"]["mme_status"] == "unavailable"


def test_frontend_history_copy_mentions_insufficient():
    root = Path(__file__).resolve().parents[1] / "frontend" / "src"
    clinician = (
        root / "components/substance/ClinicianOpioidSafetyTrajectoryPanel.jsx"
    ).read_text()
    assert "Insufficient longitudinal history" in clinician
