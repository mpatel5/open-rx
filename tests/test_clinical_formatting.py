"""Tests for clinical display polish."""

from __future__ import annotations

from backend.services.reports.clinical_formatting import (
    format_egfr,
    format_monitoring_line,
    polish_clinical_display,
)


def test_format_egfr_units():
    assert format_egfr(33) == "eGFR: 33 mL/min/1.73 m²"


def test_polish_continue_monitoring_wording():
    assert "monitoring potassium" in polish_clinical_display("Continue monitor potassium").lower()
    assert "COPD" in polish_clinical_display("continue monitoring copd symptoms")


def test_polish_egfr_range_and_value():
    text = polish_clinical_display("FDA maximum at eGFR 30–45 (current eGFR 34)")
    assert "eGFR 30–45" in text
    assert "eGFR: 34 mL/min/1.73 m²" in text


def test_format_monitoring_line_strips_prefix():
    assert format_monitoring_line("Monitor potassium and creatinine because of CKD") == (
        "Potassium and creatinine because of CKD"
    )
    assert "INR" in format_monitoring_line("INR every 4 weeks per anticoagulation protocol")
