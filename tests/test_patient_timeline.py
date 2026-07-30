"""Tests for patient report timeline buckets."""

from backend.services.reports.patient_report import _change_timeline_buckets


def test_change_timeline_buckets():
    regimen = {
        "regimen_plan": [
            {"medication": "Ibuprofen", "action": "Replace"},
            {"medication": "Simvastatin", "action": "Stop"},
            {"medication": "Metformin 1000 mg BID", "action": "Reduce", "dose_change": "1000 mg BID → 500 mg BID"},
            {"medication": "Empagliflozin", "action": "Add"},
        ],
    }
    buckets = _change_timeline_buckets(recommended_regimen=regimen)
    assert any("ibuprofen" in item.lower() for item in buckets["today"])
    assert any("metformin" in item.lower() for item in buckets["next_week"])
    assert any("empagliflozin" in item.lower() or "sglt2" in item.lower() for item in buckets["later"])
