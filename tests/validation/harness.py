"""Offline validation harness for OpenRx clinical reasoning.

Each case is a small structured patient record (no network normalization) plus a
compact ``expect`` block of behavioral assertions. The harness runs the core
clinical engines and returns a list of human-readable failures so the suite can
grow into a full regression battery (complete / missing_labs / conflicting_labs /
pediatric / pregnancy / ...).

Design goals:
- Deterministic and fast: feeds pre-normalized meds directly into the engines.
- Behavior-focused: assertions describe clinical behavior, not internal shapes.
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.services.data_availability.completeness import (
    build_data_completeness_report,
)
from backend.services.data_availability.consistency import build_consistency_report
from backend.services.optimization.optimized_regimen import build_recommended_regimen

CASES_DIR = Path(__file__).parent / "cases"


def load_case(case_dir: Path) -> dict:
    with open(case_dir / "case.json") as fh:
        return json.load(fh)


def discover_cases() -> list[Path]:
    if not CASES_DIR.exists():
        return []
    return sorted(p for p in CASES_DIR.iterdir() if (p / "case.json").exists())


def _generic(name: str) -> str:
    return (name or "").strip().lower().split()[0] if name else ""


def run_case(case: dict) -> dict:
    """Execute the offline engines for one case and return a normalized result."""
    patient = case.get("patient") or {}
    medications = case.get("medications") or []
    lab_assessment = case.get("lab_assessment") or {}

    completeness = build_data_completeness_report(medications, patient, lab_assessment)
    consistency = build_consistency_report(medications, patient, lab_assessment)
    regimen = build_recommended_regimen(medications, patient=patient)

    dispositions: dict[str, str] = {}
    limitations: dict[str, str] = {}
    evidence: dict[str, str] = {}
    for row in regimen.get("regimen_plan") or []:
        token = _generic(row.get("medication") or "")
        if not token:
            continue
        dispositions[token] = row.get("action") or ""
        if row.get("assessment_limitation"):
            limitations[token] = row["assessment_limitation"]
        if row.get("evidence"):
            evidence[token] = row["evidence"]

    risk_indeterminate = bool(
        completeness.get("missing")
    ) and completeness.get("confidence_level") == "low"

    return {
        "completeness": completeness,
        "consistency": consistency,
        "regimen": regimen,
        "dispositions": dispositions,
        "limitations": limitations,
        "evidence": evidence,
        "risk_indeterminate": risk_indeterminate,
    }


def evaluate(case: dict, result: dict) -> list[str]:
    """Return a list of assertion failures ([] means the case passed)."""
    expect = case.get("expect") or {}
    failures: list[str] = []
    completeness = result["completeness"]

    def check(label: str, actual, expected) -> None:
        if actual != expected:
            failures.append(f"{label}: expected {expected!r}, got {actual!r}")

    if "completeness_pct" in expect:
        check("completeness_pct", completeness.get("completeness_pct"), expect["completeness_pct"])
    if "confidence_level" in expect:
        check("confidence_level", completeness.get("confidence_level"), expect["confidence_level"])
    if "reliability" in expect:
        check("reliability", completeness.get("reliability"), expect["reliability"])
    if "risk_indeterminate" in expect:
        check("risk_indeterminate", result["risk_indeterminate"], expect["risk_indeterminate"])

    for name, pct in (expect.get("domains") or {}).items():
        actual = next((d["pct"] for d in completeness.get("domains") or [] if d["domain"] == name), None)
        check(f"domain[{name}]", actual, pct)

    for generic, action in (expect.get("dispositions") or {}).items():
        actual = result["dispositions"].get(generic.lower())
        check(f"disposition[{generic}]", actual, action)

    for generic, substr in (expect.get("assessment_limitation_contains") or {}).items():
        text = (result["limitations"].get(generic.lower()) or "").lower()
        if substr.lower() not in text:
            failures.append(
                f"assessment_limitation[{generic}]: expected to contain {substr!r}, got {text!r}"
            )

    for generic, ev in (expect.get("evidence") or {}).items():
        check(f"evidence[{generic}]", result["evidence"].get(generic.lower()), ev)

    for name in expect.get("blocked_analyses_include") or []:
        if name not in (completeness.get("blocked_analyses") or []):
            failures.append(
                f"blocked_analyses: expected to include {name!r}, got {completeness.get('blocked_analyses')!r}"
            )

    for label in expect.get("missing_includes") or []:
        labels = {m.get("label") for m in completeness.get("missing") or []}
        if label not in labels:
            failures.append(f"missing: expected to include {label!r}, got {sorted(labels)!r}")

    for label in expect.get("missing_excludes") or []:
        labels = {m.get("label") for m in completeness.get("missing") or []}
        if label in labels:
            failures.append(f"missing: expected NOT to include {label!r}")

    consistency = result["consistency"]
    if "conflict_count" in expect:
        check("conflict_count", consistency.get("conflict_count"), expect["conflict_count"])
    for conflict_type in expect.get("conflict_types") or []:
        types = {c.get("type") for c in consistency.get("conflicts") or []}
        if conflict_type not in types:
            failures.append(
                f"conflict_types: expected to include {conflict_type!r}, got {sorted(types)!r}"
            )

    return failures
