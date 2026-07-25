"""Structural guards — Milestone A legacy transition scaffolding removal."""

from __future__ import annotations

import inspect
import subprocess
from pathlib import Path


def test_generator_has_no_empty_clinical_report_stubs():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "EMPTY_" not in source


def test_generator_has_no_regimen_safety_transition_hook():
    from backend.services.reports import generator

    assert not hasattr(generator, "_run_regimen_safety_checks")


def test_generator_secondary_checks_exclude_retired_producers():
    from backend.services.reports import generator

    source = inspect.getsource(generator._run_secondary_clinical_checks)
    retired = (
        "detect_lactation_guidance",
        "check_lactation_safety",
        "check_allergy_conflicts",
        "check_contraindications",
        "check_interactions",
        "check_duplicate_therapy",
        "build_renal_dose_report",
        "build_hepatic_dose_report",
        "build_pregnancy_dose_report",
        "check_pregnancy_dosing",
        "build_geriatric_safety_report",
        "build_deprescribing_report",
    )
    for token in retired:
        assert token not in source


def test_generator_reads_all_family_reports_from_ci_result():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    for attr in (
        "ci_result.allergy_report",
        "ci_result.lactation_report",
        "ci_result.duplicate_therapy_report",
        "ci_result.contraindication_report",
        "ci_result.interaction_report",
        "ci_result.renal_dose_report",
        "ci_result.hepatic_dose_report",
        "ci_result.hepatic_override_report",
        "ci_result.pregnancy_dose_adjustment_report",
        "ci_result.reproductive_safety_report",
        "ci_result.geriatric_safety_report",
        "ci_result.deprescribing_report",
    ):
        assert attr in source
    assert "or dict(EMPTY_" not in source


def test_legacy_bundle_excludes_retired_family_reports():
    from backend.services.intelligence.legacy_adapter import LegacyClinicalBundle

    fields = {field.name for field in LegacyClinicalBundle.__dataclass_fields__.values()}
    assert "medication_safety_report_full" not in fields
    assert "lactation_report" not in fields
    assert "pregnancy_report" not in fields
    assert "geriatric_safety_report" not in fields
    assert "deprescribing_report" not in fields
    assert "guideline_report" in fields


def test_legacy_adapter_does_not_adapt_retired_family_reports():
    from backend.services.intelligence import legacy_adapter

    source = inspect.getsource(legacy_adapter.LegacyClinicalAdapter.produce_findings)
    assert "collect_pipeline_findings" not in source
    assert "adapt_lactation_report" not in source
    assert "adapt_pregnancy_report" not in source
    assert "adapt_geriatric_safety_report" not in source
    assert "adapt_medication_safety_report" not in source
    assert "adapt_hepatic_dose_report" not in source
    assert "adapt_deprescribing_report" not in source


def test_retired_producer_import_count_zero_in_generator():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-n",
            (
                r"EMPTY_.*_REPORT|"
                r"check_lactation_safety|"
                r"detect_lactation_guidance|"
                r"LegacyClinicalBundle\([^)]*medication_safety_report_full|"
                r"LegacyClinicalBundle\([^)]*lactation_report"
            ),
            str(repo_root / "backend" / "services" / "reports" / "generator.py"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in (result.stdout or "").splitlines() if line.strip()]
    assert matches == []
