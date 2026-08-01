#!/usr/bin/env python3
"""Assemble governed TAPS admission fragments into staging instrument JSON."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FRAGMENT_DIR = _REPO_ROOT / "knowledge" / "screening_instruments" / "staging" / "taps_admission"
_STAGING_OUTPUT = _REPO_ROOT / "knowledge" / "screening_instruments" / "staging" / "inst_nida_taps_v1_admission.json"
_SNAPSHOT_OUTPUT = (
    _REPO_ROOT
    / "data"
    / "knowledge_snapshots"
    / "snapshots"
    / "snap_2026_08_substance_evidence_v3"
    / "screening_instruments"
    / "inst_nida_taps_v1.json"
)

_FRAGMENT_FILES = {
    "source_verification": "source_verification.json",
    "shared_answer_options": "shared_answer_options.json",
    "taps1_questions": "taps1_questions.json",
    "taps2_questions": "taps2_questions.json",
    "branching_rules": "branching_rules.json",
    "scoring_rules": "scoring_rules.json",
    "interpretation_rules": "interpretation_rules.json",
    "presentation": "presentation.json",
    "instrument_metadata": "instrument_metadata.json",
}


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _resolve_answer_options(
    question: dict[str, Any],
    shared_options: dict[str, list[dict[str, str]]],
) -> dict[str, Any]:
    resolved = dict(question)
    ref = resolved.pop("answer_options_ref", None)
    if ref:
        resolved["answer_options"] = list(shared_options[ref])
    elif "answer_options" not in resolved:
        resolved["answer_options"] = []
    return resolved


def _resolve_questions(
    questions: list[dict[str, Any]],
    shared_options: dict[str, list[dict[str, str]]],
) -> list[dict[str, Any]]:
    return [_resolve_answer_options(question, shared_options) for question in questions]


def _content_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def assemble_instrument() -> dict[str, Any]:
    fragments = {
        key: _load_json(_FRAGMENT_DIR / filename)
        for key, filename in _FRAGMENT_FILES.items()
    }
    metadata = dict(fragments["instrument_metadata"])
    shared_options = fragments["shared_answer_options"]
    questions = _resolve_questions(fragments["taps1_questions"], shared_options)
    questions.extend(_resolve_questions(fragments["taps2_questions"], shared_options))

    instrument = {
        **metadata,
        "presentation": fragments["presentation"],
        "questions": questions,
        "branching_rules": fragments["branching_rules"],
        "scoring_rules": fragments["scoring_rules"],
        "interpretation_rules": fragments["interpretation_rules"],
        "source_verification": fragments["source_verification"],
    }
    instrument["content_hash"] = _content_hash(
        {
            "questions": instrument["questions"],
            "branching_rules": instrument["branching_rules"],
            "scoring_rules": instrument["scoring_rules"],
            "interpretation_rules": instrument["interpretation_rules"],
        }
    )
    return instrument


def main() -> None:
    instrument = assemble_instrument()
    _write_json(_STAGING_OUTPUT, instrument)
    _write_json(_SNAPSHOT_OUTPUT, instrument)
    print(f"Assembled {instrument['instrument_id']} v{instrument['version']}")
    print(f"  TAPS-1 questions: {sum(1 for q in instrument['questions'] if q.get('stage_id') == 'taps_1')}")
    print(f"  TAPS-2 questions: {sum(1 for q in instrument['questions'] if q.get('stage_id') == 'taps_2')}")
    print(f"  Total questions: {len(instrument['questions'])}")
    print(f"  Staging output: {_STAGING_OUTPUT.relative_to(_REPO_ROOT)}")
    print(f"  Snapshot output: {_SNAPSHOT_OUTPUT.relative_to(_REPO_ROOT)}")


if __name__ == "__main__":
    main()
