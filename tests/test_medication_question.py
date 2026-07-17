"""Tests for question-driven medication Q&A context."""

from backend.services.evidence.dailymed import dailymed_section_url
from backend.services.medication_question import (
    _collect_evidence_links,
    _preferred_sections_for_question,
    _question_needs_reproductive_sources,
    build_medication_question_context,
    try_deterministic_medication_answer,
)


def test_medication_question_context_is_slim_and_labeled():
    context = build_medication_question_context(
        medication="isotretinoin",
        question="Is this safe during pregnancy?",
        facts={"pregnant": True},
    )
    assert context["mode"] == "medication_question"
    assert context["medication"].lower() == "isotretinoin"
    assert context["patient_facts"]["pregnant"] is True
    assert "coverage_note" in context
    assert "label_excerpts" in context
    assert isinstance(context.get("evidence"), list)


def test_collect_evidence_links_uses_specific_label_and_section():
    evidence = _collect_evidence_links(
        medication="isotretinoin",
        ingredient="isotretinoin",
        question="Is this safe during pregnancy?",
        packet={
            "setid": "dae33df0-386c-4db5-9759-7096e770ed17",
            "ingredient": "isotretinoin",
            "title": "ISOTRETINOIN CAPSULE [ZYDUS LIFESCIENCES LIMITED]",
        },
        doc={
            "setid": "dae33df0-386c-4db5-9759-7096e770ed17",
            "title": "ISOTRETINOIN CAPSULE [ZYDUS LIFESCIENCES LIMITED]",
        },
        label_excerpts={"pregnancy": "Contraindicated in pregnancy.", "warnings": "Boxed warning."},
    )
    dailymed = next(
        (
            item
            for item in evidence
            if item.get("source") == "FDA DailyMed" and item.get("section") == "Pregnancy"
        ),
        None,
    )
    assert dailymed is not None
    assert dailymed["setid"] == "dae33df0-386c-4db5-9759-7096e770ed17"
    assert "ZYDUS" in dailymed["document_title"]
    assert "#section-42228-7" in dailymed["reference_url"]
    assert f"setid={dailymed['setid']}" in dailymed["reference_url"]
    full = next((item for item in evidence if item.get("section") == "Full label"), None)
    assert full is not None
    assert "drugInfo.cfm?setid=" in full["reference_url"]


def test_hydralazine_missed_dose_uses_honest_label_gap_answer():
    ctx = build_medication_question_context(
        medication="hydralazine",
        question="What should I know about missed dose while taking hydralazine?",
        question_id="missed_dose",
        facts={},
    )
    assert ctx["label_gap"] == "missed_dose"
    answer = try_deterministic_medication_answer(ctx)
    assert answer is not None
    assert "does not include specific instructions for missed doses" in answer
    assert "Generally," in answer
    assert "as soon as you remember" in answer.lower()
    assert "do not take extra doses" in answer.lower()


def test_label_gap_pattern_covers_storage_and_crush():
    from backend.services.medication_question import format_label_gap_answer

    storage = format_label_gap_answer(
        gap_id="storage",
        medication="hydralazine",
        label_title="HYDRALAZINE HYDROCHLORIDE TABLETS, USP",
    )
    assert storage is not None
    assert "does not include specific instructions for storage" in storage
    assert "Generally," in storage
    assert "room temperature" in storage.lower()

    crush = format_label_gap_answer(
        gap_id="crush_split",
        medication="hydralazine",
        label_title="HYDRALAZINE HYDROCHLORIDE TABLETS, USP",
    )
    assert crush is not None
    assert "crushing or splitting" in crush
    assert "Generally," in crush


def test_hydralazine_dosing_excerpt_and_section_link():
    from backend.services.evidence.dailymed import fetch_medication_qa_sections

    setid = "89afc8ef-27c4-489a-81de-3f8f65f6bbb8"
    sections = fetch_medication_qa_sections(setid)
    assert "dosage_and_administration" in sections
    assert "Initiate therapy" in sections["dosage_and_administration"]

    ctx = build_medication_question_context(
        medication="hydralazine",
        question="What should I know about best time of day while taking hydralazine?",
        facts={},
    )
    dose = ctx["label_excerpts"].get("dosage_and_administration", "")
    assert "Initiate therapy" in dose
    dailymed = next(
        (
            item
            for item in ctx["evidence"]
            if item.get("source") == "FDA DailyMed" and item.get("section") == "Dosage and Administration"
        ),
        None,
    )
    assert dailymed is not None
    assert "#section-34068-7" in dailymed["reference_url"]
    assert dailymed["setid"] == setid


def test_reproductive_question_detection():
    assert _question_needs_reproductive_sources("Is this safe during pregnancy?")
    assert not _question_needs_reproductive_sources("Should I take this with food?")


def test_preferred_sections_map_food_to_administration():
    assert _preferred_sections_for_question("Should I take this with food?")[0] == (
        "dosage_and_administration"
    )


def test_dailymed_section_url_includes_loinc_anchor():
    url = dailymed_section_url("dae33df0-386c-4db5-9759-7096e770ed17", "pregnancy")
    assert url is not None
    assert "setid=dae33df0-386c-4db5-9759-7096e770ed17" in url
    assert "#section-42228-7" in url
