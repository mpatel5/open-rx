"""Tests for geriatric safety module (catalog rules + FDA label findings)."""

import os
import tempfile

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_geriatric_safety.db")
_DOSE_DB = os.path.join(tempfile.gettempdir(), "openrx_test_geriatric_safety_dose.db")
os.environ["OPENRX_REFERENCES_DB"] = _REF_DB
os.environ["OPENRX_DOSE_RULES_DB"] = _DOSE_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.reference_db import ensure_reference_db, load_geriatric_safety_rules_catalog, seed_reference_db
from backend.services.dosing.override_engine import evaluate_guideline_overrides
from backend.services.findings.adapters import adapt_geriatric_safety_report, collect_pipeline_findings
from backend.services.findings.ranking import rank_findings
from backend.services.normalization.sig_parser import parse_medication_sig
from backend.services.reports.evidence_metadata import validate_curated_catalog_rules
from backend.services.clinical.geriatric_detection import build_geriatric_safety_report
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def _setup():
    seed_reference_db(force=True)
    ensure_reference_db()
    seed_label_fixtures()


def test_geriatric_catalog_validates():
    _setup()
    errors = validate_curated_catalog_rules(load_geriatric_safety_rules_catalog())
    assert errors == []


def test_geriatric_safety_skips_younger_patients():
    _setup()
    patient = {"age": 64}
    meds = [_med("Diazepam 5 mg tablet", "diazepam")]
    report = build_geriatric_safety_report(meds, patient)
    assert report["eligible"] is False
    assert report["findings"] == []


def test_long_acting_benzodiazepine_rule():
    _setup()
    patient = {"age": 72}
    meds = [_med("Diazepam 5 mg tablet", "diazepam")]
    report = build_geriatric_safety_report(meds, patient)
    rule_ids = {item["rule_id"] for item in report["findings"]}
    assert "geriatric_beers_long_acting_benzodiazepine" in rule_ids
    finding = next(item for item in report["findings"] if item["rule_id"] == "geriatric_beers_long_acting_benzodiazepine")
    assert finding.get("criterion") == "beers"
    assert finding.get("rule_type") == "geriatric_safety"


def test_fall_risk_alpha_blocker():
    _setup()
    patient = {"age": 70}
    meds = [_med("Tamsulosin 0.4 mg capsule", "tamsulosin")]
    report = build_geriatric_safety_report(meds, patient)
    assert any(item["rule_id"] == "geriatric_stopp_fall_alpha_blocker" for item in report["findings"])


def test_frailty_polypharmacy():
    _setup()
    patient = {"age": 78}
    meds = [
        _med(f"Med {index} tablet", f"generic_{index}")
        for index in range(9)
    ]
    report = build_geriatric_safety_report(meds, patient)
    assert any(item["rule_id"] == "geriatric_frailty_polypharmacy" for item in report["findings"])


def test_geriatric_label_dose_finding():
    _setup()
    patient = {"age": 72}
    sig = parse_medication_sig(
        "Zolpidem 10 mg tablet",
        ["Take 1 tablet by mouth at bedtime"],
    )
    meds = [_med("Zolpidem 10 mg tablet", "zolpidem", sig)]
    dose_report = evaluate_guideline_overrides(meds, patient)
    report = build_geriatric_safety_report(meds, patient, dose_adjustment_report=dose_report)
    label_findings = [item for item in report["findings"] if item.get("criterion") == "label"]
    assert label_findings
    assert label_findings[0]["match_type"] == "geriatric_label"


def test_geriatric_findings_enter_pipeline():
    _setup()
    patient = {"age": 72}
    meds = [_med("Diazepam 5 mg tablet", "diazepam")]
    report = build_geriatric_safety_report(meds, patient)
    findings = collect_pipeline_findings(geriatric_safety_report=report)
    ranked = rank_findings(findings)
    assert any(finding.category == "geriatric_safety" for finding in ranked)
    adapted = adapt_geriatric_safety_report(report)
    assert adapted[0].category == "geriatric_safety"
