"""Structural guards — guideline gaps legacy producer retirement."""

from __future__ import annotations

import inspect
import subprocess
from pathlib import Path


def test_legacy_adapter_does_not_adapt_guideline_gap_report():
    from backend.services.intelligence import legacy_adapter

    source = inspect.getsource(legacy_adapter.LegacyClinicalAdapter.produce_findings)
    assert "adapt_guideline_gap_report" not in source


def test_collect_pipeline_findings_does_not_adapt_guideline_gaps():
    from backend.services.findings import adapters

    source = inspect.getsource(adapters.collect_pipeline_findings)
    assert "adapt_guideline_gap_report" not in source


def test_check_guideline_adherence_does_not_emit_optimizer_findings():
    from backend.services.optimization import guidelines

    source = inspect.getsource(guidelines.check_guideline_adherence)
    assert "evaluate_guideline_optimizer_rules" not in source
    assert "include_optimizer_findings" not in source


def test_generator_uses_ci_guideline_gaps_report_as_sole_source():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "ci_result.guideline_gaps_report" in source
    assert "merge_guideline_context_with_ci_report" in source
    assert "include_optimizer_findings" not in source


def test_guidelines_module_has_no_optimizer_finding_producer():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-n",
            r"evaluate_guideline_optimizer_rules|attach_therapeutic_alternatives_to_guideline_findings",
            str(repo_root / "backend/services/optimization/guidelines.py"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in (result.stdout or "").splitlines() if line.strip()]
    assert matches == []


def test_therapeutic_alternatives_module_is_catalog_shim_only():
    from backend.services.optimization import therapeutic_alternatives

    source = inspect.getsource(therapeutic_alternatives)
    assert "attach_therapeutic" not in source
    assert "suggest_therapeutic_alternatives" in source


def test_legacy_strangler_no_longer_lists_guideline_optimizer_engine():
    from backend.services.intelligence.legacy_strangler import LEGACY_ENGINE_MODULES

    assert "guideline_optimizer" not in LEGACY_ENGINE_MODULES
