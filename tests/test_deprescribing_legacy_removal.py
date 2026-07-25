"""Structural guards — deprescribing legacy producer retirement."""

from __future__ import annotations

import inspect
import subprocess
from pathlib import Path


def test_optimization_deprescribing_module_absent():
    repo_root = Path(__file__).resolve().parents[1]
    assert not (repo_root / "backend/services/optimization/deprescribing.py").exists()


def test_backend_has_no_optimization_deprescribing_imports():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            "rg",
            "-n",
            r"optimization\.deprescribing|from backend\.services\.optimization import deprescribing",
            str(repo_root / "backend"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in (result.stdout or "").splitlines() if line.strip()]
    assert matches == []


def test_generator_reads_deprescribing_report_from_ci_result():
    from backend.services.reports import generator

    source = inspect.getsource(generator.build_clinical_report)
    assert "ci_result.deprescribing_report" in source
    assert "optimization.deprescribing" not in source
    assert "build_deprescribing_report" not in source
