"""Tests for patient report action deduplication."""

from backend.services.reports.patient_report import _change_timeline_buckets, _patient_action_key


def test_zolpidem_actions_consolidated():
    regimen = {
        "regimen_plan": [
            {"medication": "Zolpidem 10 mg", "action": "Deprescribe"},
        ],
        "changes": [
            {"medication": "Zolpidem", "action": "deprescribe"},
        ],
    }
    buckets = _change_timeline_buckets(recommended_regimen=regimen)
    later = buckets.get("later") or []
    assert len(later) == 1
    assert "zolpidem" in later[0].lower()
    assert "sleep medicine" in later[0].lower()


def test_patient_action_key_zolpidem():
    assert _patient_action_key("Discuss stopping sleep medicine") == _patient_action_key(
        "Discuss stopping Zolpidem"
    )
