"""Tests for question-driven medication Q&A context."""

from backend.services.medication_question import (
    _question_needs_reproductive_sources,
    build_medication_question_context,
)


def test_medication_question_context_is_slim_and_labeled():
    context = build_medication_question_context(
        medication="methotrexate",
        question="Is this safe during pregnancy?",
        facts={"pregnant": True, "currently_taking": True},
    )
    assert context["mode"] == "medication_question"
    assert context["medication"].lower() == "methotrexate"
    assert context["patient_facts"]["pregnant"] is True
    assert "coverage_note" in context
    assert "label_excerpts" in context
    assert isinstance(context.get("evidence"), list)
    assert context["evidence"], "pregnancy answers should include at least one source link"
    sources = {item.get("source") for item in context["evidence"]}
    assert "FDA DailyMed" in sources or any(
        "dailymed" in str(item.get("reference_url") or "").lower()
        for item in context["evidence"]
    )


def test_reproductive_question_detection():
    assert _question_needs_reproductive_sources("Is this safe during pregnancy?")
    assert not _question_needs_reproductive_sources("Should I take this with food?")
