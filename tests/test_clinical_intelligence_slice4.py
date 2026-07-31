"""Slice 4 tests — Alternative Engine scaffold."""

from __future__ import annotations

from backend.models.finding import Evidence, Finding
from backend.services.alternatives.engine import AlternativeEngine


def _trigger_finding() -> Finding:
    return Finding(
        category="contraindication",
        severity="high",
        recommendation="Avoid ACE inhibitor in pregnancy",
        rationale="Contraindicated in pregnancy",
        confidence="high",
        finding_id="crit_ace_inhibitor_pregnancy",
        medication="lisinopril",
        evidence=[
            Evidence(
                source="DailyMed",
                source_type="label",
                reference_url="https://dailymed.nlm.nih.gov/",
                citation="Contraindicated in pregnancy",
            )
        ],
        extra={"triggers_alternative_engine": True},
    )


def test_alternative_engine_requires_finding():
    engine = AlternativeEngine()
    try:
        engine.run(None, context={})  # type: ignore[arg-type]
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_alternative_engine_emits_from_guideline_knowledge():
    engine = AlternativeEngine()
    results = engine.run(
        _trigger_finding(),
        context={
            "patient": {"pregnant": True, "age": 28},
            "medications": [{"status": "found", "generic_name": "lisinopril"}],
            "guideline_chunks": [
                {
                    "text": "Use losartan or another ARB when ACE inhibitor is not tolerated.",
                    "reference_url": "https://example.org/guideline",
                }
            ],
        },
    )
    assert results
    assert results[0].parent_finding_id == "crit_ace_inhibitor_pregnancy"
    assert results[0].finding is not None
    assert results[0].finding.extra.get("alternative_engine") is True
