"""Tests — Clinical Intelligence renal dose-adjustment family (legacy producer removed)."""

from __future__ import annotations

import importlib
import inspect
import subprocess
from pathlib import Path

import pytest

from backend.models.finding import Evidence, Finding
from backend.services.intelligence.families.contraindications import (
    evaluate_contraindication_findings,
    is_contraindication_family_finding,
)
from backend.services.intelligence.families.renal_dosing import (
    CONTRAINDICATION_OWNED_ACTIONS,
    evaluate_renal_dose_findings,
    is_contraindication_owned_renal_action,
    is_renal_dose_family_finding,
)
from backend.services.intelligence.stages.merge import merge_findings
from backend.services.policy.engine import PolicyEngine
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def _ci_renal_report(patient: dict, medications: list[dict]) -> dict:
    _, report = evaluate_renal_dose_findings(patient=patient, medications=medications)
    return report


def _adjustment_signature(adjustment: dict) -> tuple:
    return (
        adjustment.get("action"),
        adjustment.get("metric_used"),
        adjustment.get("renal_value"),
        adjustment.get("medication"),
        adjustment.get("how_to_adjust"),
    )


def _assert_ci_metadata(findings: list[Finding]):
    for finding in findings:
        assert finding.engine == "clinical_intelligence"
        assert (finding.extra or {}).get("producer") == "clinical_intelligence"
        assert (finding.extra or {}).get("finding_family") == "renal_dose"


def test_ci_parity_metformin_egfr_30_45_reduce_dose():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 40}, "vitals": {"weight_kg": 70}}
    meds = [_med("Metformin 1000 mg tablet twice daily", "metformin")]
    findings, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] == 1
    assert findings[0].extra.get("action") == "reduce_dose"
    _assert_ci_metadata(findings)


def test_ci_metformin_below_30_renal_does_not_duplicate_contraindication():
    seed_label_fixtures()
    patient = {"age": 75, "sex": "male", "labs": {"egfr": 25}}
    meds = [_med("Metformin 500 mg daily", "metformin")]
    renal_findings, renal_report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert renal_report["adjustment_count"] == 0
    assert not any(f.category == "contraindication" for f in renal_findings)
    contra_findings, _ = evaluate_contraindication_findings(patient=patient, medications=meds)
    for finding in contra_findings:
        assert finding.medication == "metformin"
        assert finding.category == "contraindication"


def test_ci_parity_gabapentin_crcl_bands():
    seed_label_fixtures()
    patient = {
        "age": 80,
        "sex": "male",
        "labs": {"creatinine": 2.0},
        "vitals": {"weight_kg": 70},
    }
    meds = [_med("Gabapentin 600 mg TID", "gabapentin")]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    adj = report["adjustments"][0]
    assert adj["metric_used"] in {"crcl", "egfr"}
    assert adj["action"] in {"reduce_dose", "extend_interval", "review_label"}


def test_ci_parity_gentamicin_interval_extension():
    seed_label_fixtures()
    patient = {"age": 65, "sex": "male", "labs": {"creatinine": 1.8}, "vitals": {"weight_kg": 80}}
    meds = [_med("Gentamicin 80 mg IV daily", "gentamicin")]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] >= 1
    assert any(
        adj.get("action") == "extend_interval"
        for adj in report["adjustments"]
    )


def test_ci_parity_sulfamethoxazole_label_reference_moderate_renal():
    seed_label_fixtures()
    patient = {"age": 76, "sex": "female", "labs": {"egfr": 42}}
    meds = [_med("TMP-SMX DS BID x7 days", "sulfamethoxazole")]
    findings, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] == 1
    adj = report["adjustments"][0]
    assert adj["action"] in {"reduce_dose", "review_label"}
    assert "cannot be monitored" not in (adj.get("how_to_adjust") or "").lower()
    if adj["action"] == "review_label":
        assert findings[0].extra.get("clinical_interpretation") == "review"


def test_ci_sulfamethoxazole_severe_renal_not_in_renal_family():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 28}}
    meds = [_med("Bactrim DS tablet", "sulfamethoxazole")]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] == 0


def test_ci_parity_calculated_egfr_from_creatinine():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"creatinine": 1.4}, "vitals": {"weight_kg": 70}}
    meds = [_med("Metformin 1000 mg tablet twice daily", "metformin")]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["renal_function"].get("egfr") is not None
    assert report["adjustment_count"] >= 0


def test_ci_missing_renal_labs_note():
    seed_label_fixtures()
    _, report = evaluate_renal_dose_findings(
        patient={},
        medications=[_med("Metformin", "metformin")],
    )
    assert report["adjustment_count"] == 0
    assert "requires eGFR" in (report.get("note") or "")


def test_ci_unknown_medication_skipped():
    seed_label_fixtures()
    _, report = evaluate_renal_dose_findings(
        patient={"labs": {"egfr": 40}},
        medications=[{"status": "not_found", "raw_name": "Unknown Drug"}],
    )
    assert report["adjustment_count"] == 0


def test_ci_evidence_provenance():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 40}, "vitals": {"weight_kg": 70}}
    meds = [_med("Metformin 1000 mg tablet twice daily", "metformin")]
    findings, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert findings[0].evidence
    assert report["adjustments"][0].get("reference_url")
    assert report["adjustments"][0].get("source") == "dailymed_spl"


def test_ci_multiple_simultaneous_renal_findings():
    seed_label_fixtures()
    patient = {"age": 80, "sex": "male", "labs": {"creatinine": 2.0}, "vitals": {"weight_kg": 70}}
    meds = [
        _med("Metformin 1000 mg BID", "metformin"),
        _med("Gabapentin 600 mg TID", "gabapentin"),
    ]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] >= 2


def test_ci_negative_no_renal_meds():
    seed_label_fixtures()
    patient = {"age": 55, "labs": {"egfr": 55}}
    meds = [_med("Lisinopril 10 mg daily", "lisinopril")]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] == 0


def test_ci_negative_adequate_egfr_metformin_no_dose_change_needed():
    seed_label_fixtures()
    patient = {"age": 50, "sex": "male", "labs": {"egfr": 90}}
    meds = [_med("Metformin 500 mg daily", "metformin")]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] == 1
    assert report["adjustments"][0]["action"] == "no_adjustment"


def test_ci_parity_dialysis_adjustment():
    seed_label_fixtures()
    import json
    import sqlite3
    from datetime import datetime, timezone
    from backend.dose_rule_db import DB_PATH, seed_dose_rule_db

    excerpt = (
        "[Dosage and Administration] Example renally cleared drug. "
        "In patients receiving hemodialysis, reduce the dose by 50% after dialysis."
    )
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()
    cur.execute(
        """
        INSERT INTO dose_rule_documents
        (ingredient, setid, title, reference_url, dosing_excerpt, label_sections_json, source, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(ingredient) DO UPDATE SET
            dosing_excerpt = excluded.dosing_excerpt,
            updated_at = excluded.updated_at
        """,
        (
            "dialysis_test_drug",
            "fixture-dialysis-test",
            "Dialysis Test Drug",
            "https://dailymed.nlm.nih.gov/fixture/dialysis_test_drug",
            excerpt,
            json.dumps({"dosage": excerpt}),
            "dailymed_spl",
            now,
        ),
    )
    conn.commit()
    conn.close()
    seed_dose_rule_db(enrich_dailymed=False)

    patient = {"on_dialysis": True, "dialysis_type": "hd", "labs": {"egfr": 12}}
    meds = [{
        "status": "found",
        "raw_name": "Dialysis Test Drug 100 mg",
        "generic_name": "dialysis_test_drug",
        "related": {"IN": ["dialysis_test_drug"]},
    }]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["adjustment_count"] >= 1
    assert any(adj.get("metric_used") == "dialysis" for adj in report["adjustments"])


def test_ci_cross_metric_fallback_uses_calculated_crcl():
    seed_label_fixtures()
    patient = {
        "age": 80,
        "sex": "male",
        "labs": {"creatinine": 2.0},
        "vitals": {"weight_kg": 70},
    }
    meds = [_med("Gabapentin 600 mg TID", "gabapentin")]
    _, report = evaluate_renal_dose_findings(patient=patient, medications=meds)
    assert report["renal_function"].get("crcl") is not None
    assert report["adjustment_count"] >= 1


def test_policy_preserves_and_ranks_renal_findings():
    seed_label_fixtures()
    patient = {"age": 70, "sex": "female", "labs": {"egfr": 40}, "vitals": {"weight_kg": 70}}
    meds = [_med("Metformin 1000 mg tablet twice daily", "metformin")]
    findings, _ = evaluate_renal_dose_findings(patient=patient, medications=meds)
    ranked = PolicyEngine().apply(findings).findings
    assert len(ranked) == 1
    assert ranked[0].severity in {"high", "moderate", "low"}


def test_merge_replaces_legacy_renal_findings():
    evidence = [Evidence(source="FDA DailyMed", source_type="label", reference_url="https://dailymed.nlm.nih.gov/")]
    legacy = Finding(
        category="renal_dose",
        severity="moderate",
        recommendation="Reduce dose",
        rationale="eGFR 40",
        evidence=evidence,
        confidence="high",
        medication="metformin",
        finding_id="legacy-renal-1",
        engine="renal_dosing",
    )
    ci = Finding(
        category="renal_dose",
        severity="moderate",
        recommendation="Reduce dose",
        rationale="eGFR 40",
        evidence=evidence,
        confidence="high",
        medication="metformin",
        finding_id="renal-metformin-40",
        engine="clinical_intelligence",
        extra={"finding_family": "renal_dose", "producer": "clinical_intelligence"},
    )
    merged = merge_findings(
        legacy_findings=[legacy],
        governed_findings=[],
        renal_dose_findings=[ci],
    )
    assert len(merged) == 1
    assert merged[0].engine == "clinical_intelligence"
    assert is_renal_dose_family_finding(legacy)
    assert not is_contraindication_family_finding(legacy)


def test_generator_reads_renal_dose_from_ci():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "ci_result.renal_dose_report" in source
    assert "EMPTY_RENAL_DOSE_REPORT" not in source


def test_contraindication_owned_actions_constant():
    assert "contraindicated" in CONTRAINDICATION_OWNED_ACTIONS
    assert "avoid" in CONTRAINDICATION_OWNED_ACTIONS


def test_ci_family_imports_neutral_detection_only():
    source = inspect.getsource(
        __import__(
            "backend.services.intelligence.families.renal_dosing",
            fromlist=["evaluate_renal_dose_findings"],
        )
    )
    assert "clinical.renal_dosing_detection" in source
    assert "dosing.adjustments" not in source
    assert "dosing.label_engine" not in source


def test_legacy_adjustments_producer_removed():
    adjustments = importlib.import_module("backend.services.dosing.adjustments")
    assert not hasattr(adjustments, "build_renal_dose_report")


def test_legacy_producer_import_count_zero():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-l",
            r"dosing\.adjustments import build_renal_dose_report|from backend\.services\.dosing\.adjustments import.*build_renal_dose_report",
            "--glob",
            "*.py",
            str(repo_root),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in (result.stdout or "").splitlines() if line.strip()]
    assert matches == []


def test_reconcile_renal_severe_impairment_removed():
    label_engine = importlib.import_module("backend.services.dosing.label_engine")
    assert not hasattr(label_engine, "_reconcile_renal_severe_impairment_actions")
