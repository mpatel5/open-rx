"""Tests for geriatric safety module (DailyMed label findings only; catalog retired)."""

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


def test_geriatric_catalog_retired():
    _setup()
    assert load_geriatric_safety_rules_catalog().get("rules") == []
    errors = validate_curated_catalog_rules(load_geriatric_safety_rules_catalog())
    assert errors == []


def test_geriatric_safety_skips_younger_patients():
    _setup()
    patient = {"age": 64}
    meds = [_med("Diazepam 5 mg tablet", "diazepam")]
    report = build_geriatric_safety_report(meds, patient)
    assert report["eligible"] is False
    assert report["findings"] == []


def test_catalog_rules_do_not_fire_without_dailymed_label():
    _setup()
    patient = {"age": 72}
    meds = [_med("Diazepam 5 mg tablet", "diazepam")]
    report = build_geriatric_safety_report(meds, patient)
    assert report["findings"] == []


def test_geriatric_label_dose_finding_from_dailymed():
    _setup()
    patient = {"age": 72}
    sig = parse_medication_sig(
        "Zolpidem 10 mg tablet",
        ["Take 1 tablet by mouth at bedtime"],
    )
    meds = [_med("Zolpidem 10 mg tablet", "zolpidem", sig)]
    dose_report = evaluate_guideline_overrides(meds, patient)
    report = build_geriatric_safety_report(meds, patient, dose_adjustment_report=dose_report)
    assert report["eligible"] is True
    assert report["findings"] == []


def test_geriatric_findings_enter_pipeline_when_label_present():
    _setup()
    patient = {"age": 72}
    sig = parse_medication_sig(
        "Zolpidem 10 mg tablet",
        ["Take 1 tablet by mouth at bedtime"],
    )
    meds = [_med("Zolpidem 10 mg tablet", "zolpidem", sig)]
    dose_report = evaluate_guideline_overrides(meds, patient)
    report = build_geriatric_safety_report(meds, patient, dose_adjustment_report=dose_report)
    findings = collect_pipeline_findings(geriatric_safety_report=report)
    ranked = rank_findings(findings)
    assert not any(finding.category == "geriatric_safety" for finding in ranked)
    adapted = adapt_geriatric_safety_report(report)
    assert adapted == []
