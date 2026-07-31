"""Tests for multi-source Questions to Ask → answer grounding."""

from backend.services.ask_answer_grounding import (
    collect_source_excerpts_for_ask,
    enrich_review_ask_context,
    filter_ask_evidence_for_question,
    matching_actions_for_question,
    question_topic,
)


def test_question_topic_detection():
    assert question_topic("Why is lisinopril a concern in pregnancy?") == "reproductive"
    assert question_topic("What should I know about the allergy concern with Penicillin?") == "allergy"
    assert question_topic("How much does metformin cost?") is None


def test_matching_actions_prefers_pregnancy_finding():
    actions = [
        {
            "id": "a1",
            "medication": "Metformin",
            "category": "renal",
            "plain_language": "Kidney dose note",
        },
        {
            "id": "a2",
            "medication": "Lisinopril",
            "category": "pregnancy",
            "plain_language": "ACE inhibitors are a concern in pregnancy",
            "evidence": [
                {
                    "source": "FDA DailyMed",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=lisinopril",
                    "evidence_excerpt": "When pregnancy is detected, discontinue lisinopril as soon as possible.",
                    "section": "Pregnancy",
                },
                {
                    "source": "MotherToBaby",
                    "reference_url": "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
                    "evidence_excerpt": "ACE inhibitors can cause problems for a developing baby.",
                    "section": "Fact sheet",
                    "role": "co_source",
                },
                {
                    "source": "MedlinePlus",
                    "reference_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
                    "evidence_excerpt": "Do not take lisinopril if you are pregnant.",
                    "section": "Patient drug information",
                    "role": "co_source",
                },
            ],
        },
    ]
    matched = matching_actions_for_question(
        "Why is Lisinopril a concern in pregnancy?",
        actions,
    )
    assert matched and matched[0]["id"] == "a2"


def test_matching_skips_same_med_wrong_topic():
    actions = [
        {
            "id": "preg-1",
            "medication": "Lisinopril",
            "category": "pregnancy",
            "plain_language": "ACE inhibitors are a concern in pregnancy",
        },
        {
            "id": "alg-1",
            "medication": "Lisinopril",
            "category": "allergy",
            "plain_language": "Allergy conflict with ACE inhibitors",
        },
    ]
    preg = matching_actions_for_question(
        "Why is Lisinopril a concern in pregnancy?",
        actions,
    )
    assert [a["id"] for a in preg] == ["preg-1"]

    allergy = matching_actions_for_question(
        "What should I know about the allergy concern with Lisinopril?",
        actions,
    )
    assert [a["id"] for a in allergy] == ["alg-1"]


def test_collect_excerpts_uses_any_all_co_sources(monkeypatch):
    monkeypatch.setattr(
        "backend.services.ask_answer_grounding._fetch_live_excerpts",
        lambda **kwargs: None,
    )
    actions = [
        {
            "id": "preg-1",
            "medication": "Lisinopril",
            "category": "pregnancy",
            "plain_language": "ACE inhibitors are a concern in pregnancy",
            "evidence": [
                {
                    "source": "FDA DailyMed",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=lisinopril",
                    "evidence_excerpt": "Discontinue lisinopril when pregnancy is detected.",
                    "section": "Pregnancy",
                },
                {
                    "source": "MotherToBaby",
                    "reference_url": "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
                    "evidence_excerpt": "ACE inhibitors can affect the baby later in pregnancy.",
                },
                {
                    "source": "MedlinePlus",
                    "reference_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
                    "evidence_excerpt": "Do not take lisinopril if you are pregnant.",
                },
            ],
        }
    ]
    excerpts = collect_source_excerpts_for_ask(
        question="Why is Lisinopril a concern in pregnancy?",
        actions=actions,
        fetch_missing=False,
    )
    sources = {item["source"] for item in excerpts}
    assert sources == {"FDA DailyMed", "MotherToBaby", "MedlinePlus"}
    assert all(item.get("excerpt") for item in excerpts)
    assert all(item.get("role") == "co_source" for item in excerpts)


def test_pregnancy_ask_excludes_allergy_only_links(monkeypatch):
    monkeypatch.setattr(
        "backend.services.ask_answer_grounding._fetch_live_excerpts",
        lambda **kwargs: None,
    )
    actions = [
        {
            "id": "preg-1",
            "medication": "Lisinopril",
            "category": "pregnancy",
            "plain_language": "ACE inhibitors are a concern in pregnancy",
            "evidence": [
                {
                    "source": "FDA DailyMed",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=lisinopril",
                    "evidence_excerpt": "Discontinue lisinopril when pregnancy is detected.",
                    "section": "Pregnancy",
                },
                {
                    "source": "MotherToBaby",
                    "reference_url": "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
                    "evidence_excerpt": "ACE inhibitors can affect the baby later in pregnancy.",
                },
                {
                    "source": "MedlinePlus",
                    "reference_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
                    "evidence_excerpt": "Do not take lisinopril if you are pregnant.",
                },
            ],
        },
        {
            "id": "alg-1",
            "medication": "Penicillin G Potassium",
            "category": "allergy",
            "plain_language": "Allergy conflict with penicillin",
            "evidence": [
                {
                    "source": "FDA DailyMed",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=pen",
                    "evidence_excerpt": "Contraindicated in patients with a history of hypersensitivity to penicillins.",
                    "section": "Contraindications",
                },
            ],
            "supporting_references": [
                {
                    "source": "MedlinePlus",
                    "url": "https://medlineplus.gov/druginfo/meds/a685011.html",
                    "excerpt": "Penicillin is used to treat infections.",
                }
            ],
        },
    ]
    excerpts = collect_source_excerpts_for_ask(
        question="Why is Lisinopril a concern in pregnancy?",
        actions=actions,
        fetch_missing=False,
    )
    urls = {item.get("reference_url") for item in excerpts}
    sources = {item["source"] for item in excerpts}
    assert "MotherToBaby" in sources
    assert "FDA DailyMed" in sources
    assert "MedlinePlus" in sources
    assert not any("setid=pen" in str(u) for u in urls)
    assert not any("a685011" in str(u) for u in urls)


def test_allergy_ask_excludes_pregnancy_mothertobaby(monkeypatch):
    monkeypatch.setattr(
        "backend.services.ask_answer_grounding._fetch_live_excerpts",
        lambda **kwargs: None,
    )
    actions = [
        {
            "id": "preg-1",
            "medication": "Lisinopril",
            "category": "pregnancy",
            "plain_language": "ACE inhibitors are a concern in pregnancy",
            "evidence": [
                {
                    "source": "MotherToBaby",
                    "reference_url": "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
                    "evidence_excerpt": "ACE inhibitors can affect the baby later in pregnancy.",
                },
            ],
            "mothertobaby": {
                "pregnancy_excerpt": "ACE inhibitors can affect the baby later in pregnancy.",
                "reference_url": "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
            },
        },
        {
            "id": "alg-1",
            "medication": "Penicillin G Potassium",
            "category": "allergy",
            "plain_language": "Allergy conflict with penicillin",
            "evidence": [
                {
                    "source": "FDA DailyMed",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=pen",
                    "evidence_excerpt": "Contraindicated in patients with a history of hypersensitivity to penicillins.",
                    "section": "Contraindications",
                },
                {
                    "source": "MotherToBaby",
                    "reference_url": "https://mothertobaby.org/fact-sheets/penicillin/",
                    "evidence_excerpt": "Penicillin and pregnancy fact sheet.",
                },
            ],
            "supporting_references": [
                {
                    "source": "MedlinePlus",
                    "url": "https://medlineplus.gov/druginfo/meds/a685011.html",
                    "excerpt": "Penicillin is used to treat infections.",
                }
            ],
        },
    ]
    excerpts = collect_source_excerpts_for_ask(
        question="What should I know about the allergy concern with Penicillin?",
        actions=actions,
        fetch_missing=False,
    )
    sources = {item["source"] for item in excerpts}
    urls = {str(item.get("reference_url") or "") for item in excerpts}
    assert "FDA DailyMed" in sources
    assert "MedlinePlus" in sources
    assert "MotherToBaby" not in sources
    assert not any("mothertobaby" in u.lower() for u in urls)


def test_enrich_review_ask_context_attaches_excerpts_and_evidence(monkeypatch):
    monkeypatch.setattr(
        "backend.services.ask_answer_grounding._fetch_live_excerpts",
        lambda **kwargs: None,
    )
    context = {
        "actions": [
            {
                "id": "preg-1",
                "medication": "Lisinopril",
                "category": "pregnancy",
                "plain_language": "ACE inhibitors are a concern in pregnancy",
                "evidence": [
                    {
                        "source": "FDA DailyMed",
                        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=lisinopril",
                        "evidence_excerpt": "Discontinue lisinopril when pregnancy is detected.",
                    },
                    {
                        "source": "MotherToBaby",
                        "reference_url": "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
                        "evidence_excerpt": "ACE inhibitors can affect the baby later in pregnancy.",
                    },
                ],
            }
        ],
        "patient": {"pregnant": True},
    }
    enriched = enrich_review_ask_context(
        "Why is Lisinopril a concern in pregnancy?",
        context,
    )
    assert enriched.get("source_excerpts")
    assert enriched.get("ask_evidence")
    assert "equal co-sources" in (enriched.get("ask_grounding_note") or "")
    families = {item["source"] for item in enriched["ask_evidence"]}
    assert "FDA DailyMed" in families
    assert "MotherToBaby" in families
    for item in enriched["ask_evidence"]:
        assert "Supporting" not in str(item.get("source") or "")


def test_allergy_ask_keeps_dailymed_and_medlineplus_link(monkeypatch):
    monkeypatch.setattr(
        "backend.services.ask_answer_grounding._fetch_live_excerpts",
        lambda **kwargs: None,
    )
    actions = [
        {
            "id": "alg-1",
            "medication": "Penicillin G Potassium",
            "category": "allergy",
            "plain_language": "Allergy conflict with penicillin",
            "evidence": [
                {
                    "source": "FDA DailyMed",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=pen",
                    "evidence_excerpt": "Contraindicated in patients with a history of hypersensitivity to penicillins.",
                    "section": "Contraindications",
                },
            ],
            "supporting_references": [
                {
                    "source": "MedlinePlus",
                    "url": "https://medlineplus.gov/druginfo/meds/a685011.html",
                    "excerpt": "Penicillin is used to treat infections.",  # Connect blurb — not for grounding
                    "role": "patient_education",
                }
            ],
        }
    ]
    excerpts = collect_source_excerpts_for_ask(
        question="What should I know about the allergy concern with Penicillin?",
        actions=actions,
        fetch_missing=False,
    )
    by_source = {item["source"]: item for item in excerpts}
    assert "FDA DailyMed" in by_source
    assert by_source["FDA DailyMed"]["excerpt"]
    assert "MedlinePlus" in by_source
    # Link retained; ASHP summary not used as grounding text.
    assert by_source["MedlinePlus"]["reference_url"]
    assert not by_source["MedlinePlus"].get("excerpt")


def test_methotrexate_pregnancy_ask_keeps_link_only_mothertobaby(monkeypatch):
    """DailyMed grounding excerpt must not crowd out catalog MotherToBaby URL."""
    monkeypatch.setattr(
        "backend.services.ask_answer_grounding._fetch_live_excerpts",
        lambda **kwargs: None,
    )
    actions = [
        {
            "id": "mtx-preg",
            "medication": "methotrexate",
            "category": "pregnancy",
            "plain_language": (
                "Methotrexate is not safe for pregnant women and should not be "
                "taken during pregnancy."
            ),
            "section": "contraindications",
            "evidence": [
                {
                    "source": "FDA DailyMed",
                    "reference_url": (
                        "https://dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?"
                        "setid=abc#section-contraindications"
                    ),
                    "evidence_excerpt": (
                        "Methotrexate is contraindicated in pregnant women."
                    ),
                    "section": "contraindications",
                },
            ],
            "mothertobaby": {
                "database_url": "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/",
            },
        }
    ]
    excerpts = collect_source_excerpts_for_ask(
        question="Why is methotrexate a concern in pregnancy?",
        actions=actions,
        fetch_missing=False,
    )
    sources = {item["source"] for item in excerpts}
    assert "FDA DailyMed" in sources
    assert "MotherToBaby" in sources
    mtb = next(item for item in excerpts if item["source"] == "MotherToBaby")
    assert mtb["reference_url"] == "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/"


def test_fetch_live_excerpts_uses_mothertobaby_catalog_when_fetch_fails(monkeypatch):
    monkeypatch.setattr(
        "backend.services.evidence.mothertobaby.fetch_mothertobaby_record",
        lambda *args, **kwargs: None,
    )
    buckets: dict = {}
    from backend.services.ask_answer_grounding import _fetch_live_excerpts

    _fetch_live_excerpts(
        medication="methotrexate",
        question="Why is methotrexate a concern in pregnancy?",
        buckets=buckets,
    )
    assert "MotherToBaby" in buckets
    assert buckets["MotherToBaby"]["reference_url"] == (
        "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/"
    )


def test_filter_ask_evidence_omits_irrelevant_rows():
    mixed = [
        {
            "source": "MotherToBaby",
            "reference_url": "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
            "excerpt": "Pregnancy fact sheet.",
        },
        {
            "source": "FDA DailyMed",
            "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=pen",
            "section": "Contraindications",
            "excerpt": "Hypersensitivity to penicillins.",
        },
    ]
    allergy = filter_ask_evidence_for_question(
        mixed,
        "What should I know about the allergy concern with Penicillin?",
    )
    assert [item["source"] for item in allergy] == ["FDA DailyMed"]

    empty = filter_ask_evidence_for_question(
        [
            {
                "source": "MotherToBaby",
                "reference_url": "https://mothertobaby.org/fact-sheets/ace-inhibitors/",
                "excerpt": "Pregnancy fact sheet.",
            }
        ],
        "What should I know about the allergy concern with Penicillin?",
    )
    assert empty == []
