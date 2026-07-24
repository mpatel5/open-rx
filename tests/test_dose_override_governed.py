"""Governed evaluation and parity tests for clinical dose override catalog."""

import os
import tempfile

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_dose_override_governed.db")
_DOSE_DB = os.path.join(tempfile.gettempdir(), "openrx_test_dose_override_governed_dose.db")
os.environ["OPENRX_REFERENCES_DB"] = _REF_DB
os.environ["OPENRX_DOSE_RULES_DB"] = _DOSE_DB
os.environ["OPENRX_SKIP_DAILYMED_DOSE_ENRICH"] = "1"

from backend.reference_db import ensure_reference_db, seed_reference_db
from backend.services.dosing.override_engine import evaluate_guideline_overrides
from backend.services.knowledge.dose_override_parity import compare_zolpidem_geriatric_max_parity
from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)
from backend.services.normalization.sig_parser import parse_medication_sig
from tests.dose_rule_fixtures import seed_label_fixtures
from tests.med_fixtures import test_med as _med


def _setup():
    seed_reference_db(force=True)
    ensure_reference_db()
    seed_label_fixtures()


def test_governed_zolpidem_geriatric_max_fires_with_label_exceedance():
    _setup()
    snapshot = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    assert snapshot is not None
    try:
        patient = {"age": 72}
        sig = parse_medication_sig(
            "Zolpidem 10 mg tablet",
            ["Take 1 tablet by mouth at bedtime"],
        )
        medications = [_med("Zolpidem 10 mg tablet", "zolpidem", sig)]
        findings = evaluate_governed_criteria(
            patient=patient,
            medications=medications,
            snapshot=snapshot,
        )
        matches = [
            item for item in findings if item.finding_id == "crit_dose_override_zolpidem_geriatric_max"
        ]
        assert len(matches) == 1
        assert matches[0].severity in {"high", "moderate"}
    finally:
        deactivate_knowledge_snapshot()


def test_legacy_and_governed_zolpidem_geriatric_max_parity():
    _setup()
    snapshot = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    assert snapshot is not None
    try:
        patient = {"age": 72}
        sig = parse_medication_sig(
            "Zolpidem 10 mg tablet",
            ["Take 1 tablet by mouth at bedtime"],
        )
        medications = [_med("Zolpidem 10 mg tablet", "zolpidem", sig)]
        legacy_report = evaluate_guideline_overrides(medications, patient)
        legacy_adjustments = legacy_report["geriatric"]["adjustments"]
        legacy_findings = [
            {
                "rule_id": item.get("rule_id"),
                "severity": item.get("severity"),
            }
            for item in legacy_adjustments
        ]
        governed_findings = evaluate_governed_criteria(
            patient=patient,
            medications=medications,
            snapshot=snapshot,
        )
        parity = compare_zolpidem_geriatric_max_parity(
            legacy_adjustments=legacy_adjustments,
            governed_findings=governed_findings,
        )
        assert parity["legacy_fired"] is True
        assert parity["governed_fired"] is True
        assert parity["parity"] is True
        assert any(item["rule_id"] == "zolpidem_geriatric_max" for item in legacy_findings)
    finally:
        deactivate_knowledge_snapshot()
