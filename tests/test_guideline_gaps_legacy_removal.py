"""Structural guards — guideline gaps legacy producer retirement."""

from __future__ import annotations

import inspect


def test_legacy_adapter_does_not_adapt_guideline_gap_report():
    from backend.services.intelligence import legacy_adapter

    source = inspect.getsource(legacy_adapter.LegacyClinicalAdapter.produce_findings)
    assert "adapt_guideline_gap_report" not in source


def test_generator_disables_legacy_guideline_optimizer_path():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "include_optimizer_findings=False" in source
    assert "include_rag_retrieval=False" in source
    assert "merge_guideline_context_with_ci_report" in source
