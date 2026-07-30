"""Parametrized clinical validation suite.

Runs every case under ``tests/validation/cases/`` through the offline harness.
Add a new scenario by dropping a ``case.json`` into a new subdirectory — no code
changes required.
"""

from __future__ import annotations

import pytest

from tests.validation.harness import discover_cases, evaluate, load_case, run_case

_CASE_DIRS = discover_cases()


@pytest.mark.parametrize("case_dir", _CASE_DIRS, ids=[p.name for p in _CASE_DIRS])
def test_validation_case(case_dir):
    case = load_case(case_dir)
    result = run_case(case)
    failures = evaluate(case, result)
    assert not failures, f"{case_dir.name} failed:\n  " + "\n  ".join(failures)


def test_validation_suite_is_populated():
    assert _CASE_DIRS, "No validation cases discovered under tests/validation/cases/"
