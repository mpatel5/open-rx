"""Source-faithful NIDA TAPS scoring/branching regression tests (instrument remains inactive)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.eligibility import assess_instrument_availability
from backend.services.knowledge.sources.screening.registry import _instrument_from_dict
from backend.services.knowledge.snapshot import _load_snapshot

_REPO = Path(__file__).resolve().parents[1]
_V3 = "snap_2026_08_substance_evidence_v3"
_INSTRUMENT_PATH = (
    _REPO
    / "data/knowledge_snapshots/snapshots"
    / _V3
    / "screening_instruments/inst_nida_taps_v1.json"
)

FREQUENCY_NEVER = "never"
FREQUENCY_WEEKLY = "weekly"

MALE = {"demographic": [{"code": "sex", "value": "male"}]}
FEMALE = {"demographic": [{"code": "sex", "value": "female"}]}
UNKNOWN_SEX = {"demographic": []}


@pytest.fixture(scope="module")
def taps_payload() -> dict:
    return json.loads(_INSTRUMENT_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def taps_instrument(taps_payload):
    return _instrument_from_dict(taps_payload)


@pytest.fixture(scope="module")
def engine() -> ScreeningEngine:
    return ScreeningEngine()


def _label(evaluation: dict, dimension_id: str) -> str | None:
    by_dim = (evaluation.get("interpretation") or {}).get("by_dimension") or {}
    matched = by_dim.get(dimension_id) or {}
    return matched.get("label")


def _score(evaluation: dict, dimension_id: str) -> int:
    score = evaluation.get("score") or {}
    return int(score.get(dimension_id) or 0)


def test_governance_flags_unchanged(taps_payload):
    assert taps_payload["active"] is False
    assert taps_payload["clinical_validation_status"] == "approved"
    assert taps_payload["active"] is False
    assert taps_payload["emits_diagnosis"] is False
    assert taps_payload["emits_diagnosis"] is False
    snapshot = _load_snapshot(_V3)
    manifest = json.loads(
        (_REPO / "data/knowledge_snapshots/snapshots" / _V3 / "manifest.json").read_text()
    )
    assert manifest.get("production_eligible") is False
    assert snapshot is not None


def test_other_recreational_higher_risk_band_removed(taps_payload):
    band_ids = {rule.get("band_id") for rule in taps_payload.get("interpretation_rules") or []}
    assert "other_recreational_higher_risk" not in band_ids
    assert "other_recreational_problem_use" in band_ids
    assert "other_recreational_no_use" in band_ids


def test_all_taps1_never_hides_taps2(engine, taps_instrument):
    responses = {
        "taps1_tobacco": FREQUENCY_NEVER,
        "taps1_alcohol_male": FREQUENCY_NEVER,
        "taps1_illicit_drugs": FREQUENCY_NEVER,
        "taps1_prescription_meds": FREQUENCY_NEVER,
    }
    visible = engine._visible_questions(taps_instrument, responses, MALE)
    assert all(not qid.startswith("taps2_") for qid in visible)
    evaluation = engine.evaluate(instrument=taps_instrument, responses=responses, patient_facts=MALE)
    assert evaluation["emits_diagnosis"] is False
    assert evaluation["result_kind"] == "validated_screening_result"
    assert all(value == 0 for value in evaluation["score"].values())


@pytest.mark.parametrize(
    ("taps1_id", "gate_id", "dimension_id"),
    [
        ("taps1_tobacco", "taps2_tobacco_gate", "tobacco"),
        ("taps1_alcohol_male", "taps2_alcohol_gate", "alcohol"),
        ("taps1_illicit_drugs", "taps2_marijuana_gate", "marijuana"),
        ("taps1_prescription_meds", "taps2_opioid_rx_gate", "opioid_rx"),
    ],
)
def test_each_taps1_category_reveals_gate_only(
    engine, taps_instrument, taps1_id, gate_id, dimension_id
):
    responses = {
        "taps1_tobacco": FREQUENCY_NEVER,
        "taps1_alcohol_male": FREQUENCY_NEVER,
        "taps1_illicit_drugs": FREQUENCY_NEVER,
        "taps1_prescription_meds": FREQUENCY_NEVER,
        taps1_id: FREQUENCY_WEEKLY,
    }
    visible = engine._visible_questions(taps_instrument, responses, MALE)
    assert gate_id in visible
    if dimension_id == "tobacco":
        assert "taps2_tobacco_more_than_10" not in visible
        assert "taps2_tobacco_within_30min" not in visible
    if dimension_id == "alcohol":
        assert "taps2_alcohol_failed_control" not in visible
        assert "taps2_alcohol_5plus_male" not in visible
    if dimension_id == "marijuana":
        assert "taps2_marijuana_urge" not in visible
    if dimension_id == "opioid_rx":
        assert "taps2_opioid_rx_failed_control" not in visible
        assert "taps2_sedative_rx_gate" in visible
        assert "taps2_stimulant_rx_gate" in visible


def test_taps2_gate_no_score_zero_no_use(engine, taps_instrument):
    responses = {
        "taps1_tobacco": FREQUENCY_WEEKLY,
        "taps2_tobacco_gate": "no",
    }
    visible = engine._visible_questions(taps_instrument, responses, MALE)
    assert "taps2_tobacco_more_than_10" not in visible
    evaluation = engine.evaluate(instrument=taps_instrument, responses=responses, patient_facts=MALE)
    assert _score(evaluation, "tobacco") == 0
    assert _label(evaluation, "tobacco") == "No Use in Past 3 Months"


def test_taps2_gate_yes_reveals_followups(engine, taps_instrument):
    responses = {
        "taps1_tobacco": FREQUENCY_WEEKLY,
        "taps2_tobacco_gate": "yes",
    }
    visible = engine._visible_questions(taps_instrument, responses, MALE)
    assert "taps2_tobacco_more_than_10" in visible
    assert "taps2_tobacco_within_30min" in visible


def test_male_alcohol_path(engine, taps_instrument):
    responses = {
        "taps1_alcohol_male": FREQUENCY_WEEKLY,
        "taps2_alcohol_gate": "yes",
    }
    visible = engine._visible_questions(taps_instrument, responses, MALE)
    assert "taps1_alcohol_male" in visible
    assert "taps1_alcohol_female" not in visible
    assert "taps2_alcohol_5plus_male" in visible
    assert "taps2_alcohol_4plus_female" not in visible


def test_female_alcohol_path(engine, taps_instrument):
    responses = {
        "taps1_alcohol_female": FREQUENCY_WEEKLY,
        "taps2_alcohol_gate": "yes",
    }
    visible = engine._visible_questions(taps_instrument, responses, FEMALE)
    assert "taps1_alcohol_female" in visible
    assert "taps1_alcohol_male" not in visible
    assert "taps2_alcohol_4plus_female" in visible
    assert "taps2_alcohol_5plus_male" not in visible


def test_unknown_sex_hides_sex_specific_alcohol_items(engine, taps_instrument):
    responses = {
        "taps1_tobacco": FREQUENCY_NEVER,
        "taps1_illicit_drugs": FREQUENCY_NEVER,
        "taps1_prescription_meds": FREQUENCY_NEVER,
    }
    visible = engine._visible_questions(taps_instrument, responses, UNKNOWN_SEX)
    assert "taps1_alcohol_male" not in visible
    assert "taps1_alcohol_female" not in visible


@pytest.mark.parametrize(
    ("dimension_id", "responses", "expected_score", "expected_label", "facts"),
    [
        (
            "tobacco",
            {"taps1_tobacco": FREQUENCY_WEEKLY, "taps2_tobacco_gate": "yes"},
            1,
            "Problem Use",
            MALE,
        ),
        (
            "tobacco",
            {
                "taps1_tobacco": FREQUENCY_WEEKLY,
                "taps2_tobacco_gate": "yes",
                "taps2_tobacco_more_than_10": "yes",
            },
            2,
            "Higher Risk",
            MALE,
        ),
        (
            "tobacco",
            {
                "taps1_tobacco": FREQUENCY_WEEKLY,
                "taps2_tobacco_gate": "yes",
                "taps2_tobacco_more_than_10": "yes",
                "taps2_tobacco_within_30min": "yes",
            },
            3,
            "Higher Risk",
            MALE,
        ),
        (
            "alcohol",
            {
                "taps1_alcohol_male": FREQUENCY_WEEKLY,
                "taps2_alcohol_gate": "yes",
                "taps2_alcohol_5plus_male": "yes",
                "taps2_alcohol_failed_control": "yes",
                "taps2_alcohol_concern": "yes",
            },
            4,
            "Higher Risk",
            MALE,
        ),
        (
            "alcohol",
            {
                "taps1_alcohol_female": FREQUENCY_WEEKLY,
                "taps2_alcohol_gate": "yes",
                "taps2_alcohol_4plus_female": "yes",
            },
            2,
            "Higher Risk",
            FEMALE,
        ),
        (
            "marijuana",
            {
                "taps1_illicit_drugs": FREQUENCY_WEEKLY,
                "taps2_marijuana_gate": "yes",
                "taps2_marijuana_urge": "yes",
                "taps2_marijuana_concern": "yes",
            },
            3,
            "Higher Risk",
            MALE,
        ),
        (
            "cocaine_meth",
            {
                "taps1_illicit_drugs": FREQUENCY_WEEKLY,
                "taps2_cocaine_meth_gate": "yes",
                "taps2_cocaine_meth_weekly": "no",
                "taps2_cocaine_meth_concern": "yes",
            },
            2,
            "Higher Risk",
            MALE,
        ),
        (
            "heroin",
            {
                "taps1_illicit_drugs": FREQUENCY_WEEKLY,
                "taps2_heroin_gate": "yes",
                "taps2_heroin_failed_control": "no",
                "taps2_heroin_concern": "no",
            },
            1,
            "Problem Use",
            MALE,
        ),
        (
            "opioid_rx",
            {
                "taps1_prescription_meds": FREQUENCY_WEEKLY,
                "taps2_opioid_rx_gate": "yes",
                "taps2_opioid_rx_failed_control": "yes",
                "taps2_opioid_rx_concern": "yes",
            },
            3,
            "Higher Risk",
            MALE,
        ),
        (
            "sedative_rx",
            {
                "taps1_prescription_meds": FREQUENCY_WEEKLY,
                "taps2_sedative_rx_gate": "yes",
                "taps2_sedative_rx_urge": "yes",
                "taps2_sedative_rx_concern": "no",
            },
            2,
            "Higher Risk",
            MALE,
        ),
        (
            "stimulant_rx",
            {
                "taps1_prescription_meds": FREQUENCY_WEEKLY,
                "taps2_stimulant_rx_gate": "yes",
                "taps2_stimulant_rx_weekly": "no",
                "taps2_stimulant_rx_concern": "no",
            },
            1,
            "Problem Use",
            MALE,
        ),
        (
            "other_recreational",
            {
                "taps1_illicit_drugs": FREQUENCY_WEEKLY,
                "taps2_other_recreational_gate": "yes",
                "taps2_other_recreational_drugs_used": "spice",
            },
            1,
            "Problem Use",
            MALE,
        ),
        (
            "other_recreational",
            {
                "taps1_illicit_drugs": FREQUENCY_WEEKLY,
                "taps2_other_recreational_gate": "no",
            },
            0,
            "No Use in Past 3 Months",
            MALE,
        ),
    ],
)
def test_dimension_score_boundaries(
    engine,
    taps_instrument,
    dimension_id,
    responses,
    expected_score,
    expected_label,
    facts,
):
    evaluation = engine.evaluate(
        instrument=taps_instrument,
        responses=responses,
        patient_facts=facts,
    )
    assert _score(evaluation, dimension_id) == expected_score
    assert _label(evaluation, dimension_id) == expected_label
    assert evaluation["emits_diagnosis"] is False
    assert evaluation["result_kind"] == "validated_screening_result"
    assert evaluation["display_as_diagnosis"] is False
    assert (evaluation.get("interpretation") or {}).get("result_kind") != "diagnosis"


def test_no_unreachable_interpretation_bands(taps_payload):
    scoring = taps_payload["scoring_rules"]
    max_by_dim = {
        dim["dimension_id"]: sum(1 for _ in dim.get("items") or [])
        for dim in scoring["dimensions"]
    }
    max_by_dim["alcohol"] = 4
    for rule in taps_payload["interpretation_rules"]:
        when = rule.get("when") or {}
        dim = when.get("dimension_id")
        minimum = when.get("minimum_score")
        if minimum is None:
            continue
        assert int(minimum) <= int(max_by_dim[dim]), (
            f"{rule.get('band_id')} requires {minimum} but max reachable is {max_by_dim[dim]}"
        )


def test_inactive_instrument_not_offered_as_production_active(taps_payload):
    snapshot = _load_snapshot(_V3)
    availability = assess_instrument_availability(taps_payload, snapshot=snapshot)
    assert availability.get("optional_screening_available") is not True
    assert availability["available"] is False
