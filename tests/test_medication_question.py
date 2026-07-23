"""Tests for question-driven medication Q&A context."""

from backend.services.evidence.dailymed import dailymed_section_url
from backend.services.medication_question import (
    _collect_evidence_links,
    _preferred_sections_for_question,
    _question_needs_reproductive_sources,
    build_medication_question_context,
    format_dual_source_gap_answer,
    format_food_administration_answer,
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
    assert isinstance(context.get("source_excerpts"), list)
    assert "source_excerpts" in context["coverage_note"]
    assert "equal co-sources" in context["coverage_note"]


def test_collect_evidence_links_uses_specific_label_and_section(monkeypatch):
    monkeypatch.setattr(
        "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
        lambda *args, **kwargs: {
            "title": "Isotretinoin",
            "document_title": "Isotretinoin",
            "reference_url": "https://medlineplus.gov/druginfo/meds/a681001.html",
        },
    )
    monkeypatch.setattr(
        "backend.services.evidence.mothertobaby.fetch_mothertobaby_record",
        lambda *args, **kwargs: None,
    )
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
    assert "as soon as you remember" in answer.lower()
    assert "do not take extra doses" in answer.lower() or "According to MedlinePlus" in answer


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
    preferred = _preferred_sections_for_question("Should I take this with food?")
    assert preferred[0] == "patient_package_insert"
    assert "dosage_and_administration" in preferred


def test_methylprednisolone_food_answer_uses_medlineplus_not_gap_boilerplate():
    mp = {
        "reference_url": "https://medlineplus.gov/druginfo/meds/a682795.html",
        "administration_excerpt": (
            "Methylprednisolone may cause an upset stomach. "
            "Take methylprednisolone with food or milk."
        ),
    }
    ctx = {
        "medication": "Medrol",
        "question": "Should I take Medrol with food?",
        "question_id": "with_food",
        "label_gap": "with_food",
        "label_excerpts": {},
        "medlineplus_administration": mp,
    }
    answer = try_deterministic_medication_answer(ctx)
    assert answer is not None
    assert "According to MedlinePlus" in answer
    assert "does not include specific instructions" not in answer
    assert "take methylprednisolone with food or milk" in answer.lower()
    assert "upset stomach" not in answer.lower()
    assert "What special dietary instructions" not in answer


def test_format_food_administration_answer_prefers_take_with_food_sentence():
    answer = format_food_administration_answer(
        medication="methylprednisolone",
        label_excerpts={},
        medlineplus_record={
            "administration_summary": (
                "What special dietary instructions should I follow? "
                "Your doctor may instruct you to follow a low-sodium diet. "
                "Methylprednisolone may cause an upset stomach. "
                "Take methylprednisolone with food or milk."
            ),
            "administration_excerpt": (
                "Methylprednisolone may cause an upset stomach. "
                "Take methylprednisolone with food or milk."
            ),
        },
    )
    assert answer is not None
    assert answer.startswith("According to MedlinePlus")
    assert "take methylprednisolone with food or milk" in answer.lower()
    assert "upset stomach" not in answer.lower()
    assert "What special dietary instructions" not in answer


def test_food_answer_prefers_medlineplus_when_sources_disagree():
    answer = format_food_administration_answer(
        medication="Medrol",
        label_title="METHYLPREDNISOLONE TABLETS",
        label_excerpts={
            "dosage_and_administration": "May be taken without regard to meals.",
        },
        medlineplus_record={
            "administration_excerpt": (
                "Methylprednisolone may cause an upset stomach. "
                "Take methylprednisolone with food or milk."
            ),
        },
    )
    assert answer is not None
    assert "According to MedlinePlus, take methylprednisolone with food or milk" in answer
    assert "without regard to meals" not in answer
    assert "upset stomach" not in answer.lower()


def test_format_food_administration_answer_uses_label_when_only_label_has_guidance():
    answer = format_food_administration_answer(
        medication="hydralazine",
        label_title="HYDRALAZINE TABLETS",
        label_excerpts={
            "patient_package_insert": "Take hydralazine with food if it upsets your stomach.",
        },
        medlineplus_record={
            "reference_url": "https://medlineplus.gov/druginfo/meds/a601014.html",
            "title": "Hydralazine",
        },
    )
    assert answer is not None
    assert "According to the FDA label" in answer
    assert "with food" in answer.lower()
    assert "MedlinePlus patient information was also checked" not in answer


def test_methylprednisolone_food_context_includes_medlineplus_excerpt(monkeypatch):
    mp = {
        "title": "Methylprednisolone",
        "document_title": "Methylprednisolone",
        "reference_url": "https://medlineplus.gov/druginfo/meds/a682795.html",
        "administration_excerpt": (
            "Methylprednisolone may cause an upset stomach. "
            "Take methylprednisolone with food or milk."
        ),
    }

    def _fake_fetch(*args, **kwargs):
        return mp

    def _fake_enrich(record):
        return record

    monkeypatch.setattr(
        "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
        _fake_fetch,
    )
    monkeypatch.setattr(
        "backend.services.evidence.medlineplus.enrich_medlineplus_administration",
        _fake_enrich,
    )

    ctx = build_medication_question_context(
        medication="Medrol",
        question="Should I take Medrol with food?",
        question_id="with_food",
        facts={},
    )
    assert ctx["label_gap"] == "with_food"
    assert ctx["medlineplus_administration"] is not None
    answer = try_deterministic_medication_answer(ctx)
    assert answer is not None
    assert "with food or milk" in answer.lower()
    mp_excerpt = next(
        (
            item
            for item in ctx.get("source_excerpts") or []
            if item.get("source") == "MedlinePlus"
        ),
        None,
    )
    assert mp_excerpt is not None
    assert "with food or milk" in mp_excerpt.get("excerpt", "").lower()
    evidence = ctx.get("evidence") or []
    assert len(evidence) == 1
    mp_link = next(item for item in evidence if item.get("source") == "MedlinePlus")
    assert mp_link["section"] == "How to take this medicine"


def test_experiencing_side_effect_question_id_prefers_adverse_warnings():
    preferred = _preferred_sections_for_question(
        "I'm noticing something while taking lisinopril.",
        question_id="experiencing_side_effect",
    )
    assert preferred[0] == "adverse_reactions"
    assert "warnings" in preferred


def test_preferred_sections_map_experiential_side_effect_text():
    preferred = _preferred_sections_for_question(
        "I'm experiencing dizziness while taking lisinopril. "
        "According to the medication label, is this a known side effect?"
    )
    assert preferred[0] == "adverse_reactions"


def test_missed_dose_not_gap_when_patient_label_has_instructions():
    from backend.services.medication_question import detect_label_gap

    excerpts = {
        "dosage_and_administration": "Usual adult dose: 50 mg once daily.",
        "patient_package_insert": (
            "If you miss a dose, take it as soon as you remember. "
            "If it is close to your next dose, do not take the missed dose. "
            "Just take the next dose at your regular time."
        ),
    }
    assert detect_label_gap(
        "What should I know about missed dose?",
        excerpts,
        question_id="missed_dose",
    ) is None


def test_truncate_qa_section_keeps_late_missed_dose_cue():
    from backend.services.evidence.dailymed import truncate_qa_section_text

    lead = "Patient Information for EXAMPLE. " * 40
    cue = (
        "If you miss a dose, take it as soon as you remember. "
        "If it is close to your next dose, do not take the missed dose."
    )
    text = lead + cue
    assert "miss a dose" not in text[:900].lower()
    truncated = truncate_qa_section_text(text, 900)
    assert "miss a dose" in truncated.lower()
    assert "as soon as you remember" in truncated.lower()


def test_missed_dose_uses_medlineplus_when_label_silent():
    answer = format_dual_source_gap_answer(
        gap_id="missed_dose",
        medication="Medrol",
        label_title="METHYLPREDNISOLONE TABLETS",
        label_excerpts={},
        medlineplus_record={
            "topic_excerpt": (
                "If you miss a dose, take it as soon as you remember. "
                "If it is almost time for your next dose, skip the missed dose."
            ),
        },
    )
    assert answer is not None
    assert "does not include specific instructions for missed doses" not in answer
    assert "According to MedlinePlus" in answer
    assert "as soon as you remember" in answer.lower()


def test_storage_uses_medlineplus_without_refrigeration_caveat():
    answer = format_dual_source_gap_answer(
        gap_id="storage",
        medication="Medrol",
        label_title="METHYLPREDNISOLONE TABLETS",
        label_excerpts={},
        medlineplus_record={
            "topic_excerpt": (
                "Store it at room temperature and away from excess heat and moisture "
                "(not in the bathroom)."
            ),
        },
    )
    assert answer is not None
    assert "does not include specific instructions for storage" not in answer
    assert "According to MedlinePlus, store it at room temperature" in answer
    assert "refrigeration" not in answer.lower()
    assert "how to store Medrol" in answer


def test_storage_infers_from_keep_wording():
    from backend.services.medication_question import _infer_patient_topic_gap

    assert _infer_patient_topic_gap("Where should I keep Medrol?", None) == "storage"


def test_storage_falls_back_to_gap_answer_when_sources_empty():
    answer = try_deterministic_medication_answer({
        "medication": "Medrol",
        "question": "How do I store this?",
        "question_id": "storage",
        "label_gap": None,
        "label_excerpts": {},
        "medlineplus_record": None,
    })
    assert answer is not None
    assert "Generally," in answer
    assert "bathroom cabinet" in answer.lower()
    assert "does not include specific instructions for storage" in answer


def test_cozaar_missed_dose_uses_label_not_gap():
    ctx = build_medication_question_context(
        medication="Cozaar",
        question="What should I know about missed dose while taking Cozaar?",
        question_id="missed_dose",
        facts={},
    )
    assert ctx["label_gap"] is None
    ppi = (ctx.get("label_excerpts") or {}).get("patient_package_insert") or ""
    assert "miss" in ppi.lower()
    assert "as soon as you remember" in ppi.lower()
    answer = try_deterministic_medication_answer(ctx)
    assert answer is not None
    assert "According to MedlinePlus" in answer
    assert "as soon as you remember" in answer.lower()
    evidence = next(
        (
            item
            for item in ctx.get("evidence") or []
            if item.get("section") == "Patient Package Insert"
        ),
        None,
    )
    assert evidence is not None
    assert "#section-42230-3" in evidence["reference_url"]


def test_dailymed_section_url_includes_loinc_anchor():
    url = dailymed_section_url("dae33df0-386c-4db5-9759-7096e770ed17", "pregnancy")
    assert url is not None
    assert "setid=dae33df0-386c-4db5-9759-7096e770ed17" in url
    assert "#section-42228-7" in url
