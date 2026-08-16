"""Phase 1F — hyperkalemia RAAS triple guideline optimizer vertical slice parity tests."""

import pytest

from backend.services.knowledge.governed_evaluator import evaluate_governed_criteria
from backend.services.knowledge.snapshot import _load_snapshot


@pytest.fixture
def guideline_snapshot_active():
    snapshot = _load_snapshot("snap_2026_08_guideline_hyperkalemia_v1")
    if snapshot is None:
        pytest.skip("Source-extracted hyperkalemia snapshot not available.")
    yield snapshot


def _lisinopril_med():
    return {
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 20 mg",
        "rxcui": "29046",
        "related": {"IN": ["lisinopril"]},
        "related_concepts": ["ACE Inhibitor"],
    }


def _spironolactone_med():
    return {
        "status": "found",
        "generic_name": "spironolactone",
        "raw_name": "Spironolactone 25 mg",
        "rxcui": "9997",
        "related": {"IN": ["spironolactone"]},
        "related_concepts": ["Aldosterone Antagonist"],
    }


def test_governed_hyperkalemia_raas_triple_fires_with_elevated_k(guideline_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={
            "age": 72,
            "conditions": ["hypertension", "heart failure"],
            "labs": {"potassium": 5.2, "egfr": 48},
        },
        medications=[_lisinopril_med(), _spironolactone_med()],
        snapshot=guideline_snapshot_active,
    )
    assert len(findings) == 1
    finding = findings[0]
    assert finding.finding_id == "crit_src_hyperkalemia_raas_triple"
    assert finding.severity in {"high", "moderate"}
    assert finding.extra.get("matched_condition") == "hyperkalemia_raas_triple"
    assert "potassium" in finding.rationale.lower()
    assert finding.evidence
    assert finding.evidence[0].source == "FDA DailyMed"
    assert finding.evidence[0].source_type == "dailymed_label"
    assert "dailymed.nlm.nih.gov" in (finding.evidence[0].reference_url or "")
    assert "spironolactone can cause hyperkalemia" in (finding.evidence[0].evidence_excerpt or "").lower()
    assert "triple threat" not in (finding.evidence[0].evidence_excerpt or "").lower()


def test_governed_hyperkalemia_raas_triple_skips_when_k_normal(guideline_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={
            "age": 72,
            "conditions": ["hypertension"],
            "labs": {"potassium": 4.1},
        },
        medications=[_lisinopril_med(), _spironolactone_med()],
        snapshot=guideline_snapshot_active,
    )
    assert findings == []


def test_governed_hyperkalemia_raas_triple_skips_without_raas_pair(guideline_snapshot_active):
    findings = evaluate_governed_criteria(
        patient={"age": 72, "labs": {"potassium": 5.4}},
        medications=[_lisinopril_med()],
        snapshot=guideline_snapshot_active,
    )
    assert findings == []
