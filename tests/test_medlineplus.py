"""Tests for MedlinePlus Connect drug evidence lookup."""

from __future__ import annotations

import os
import re
import tempfile
from unittest.mock import MagicMock, patch

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_medlineplus.db")
os.environ["OPENRX_MEDLINEPLUS_CACHE_DB"] = _REF_DB
os.environ["OPENRX_RXNORM_CACHE_DB"] = os.path.join(
    tempfile.gettempdir(),
    "openrx_medlineplus_rxnorm_cache_test.db",
)

from backend.services.evidence.medlineplus import (  # noqa: E402
    _pick_best_entry,
    enrich_medlineplus_administration,
    enrich_medlineplus_pregnancy,
    enrich_medlineplus_topic,
    extract_medlineplus_administration_text,
    extract_medlineplus_health_topic_sections,
    extract_medlineplus_pregnancy_text,
    extract_medlineplus_side_effects_text,
    fetch_medlineplus_drug,
    fetch_medlineplus_health_topic,
    side_effect_symptom_options,
)
from backend.services.medication_question import _collect_evidence_links  # noqa: E402


IBUPROFEN_FEED = {
    "feed": {
        "entry": [
            {
                "title": {"_value": "Pain Relievers", "type": "text"},
                "link": [
                    {
                        "href": (
                            "https://medlineplus.gov/painrelievers.html"
                            "?utm_source=mplusconnect&utm_medium=service"
                        ),
                        "rel": "alternate",
                    }
                ],
                "summary": {
                    "type": "html",
                    "_value": "<p>Pain relievers are medicines that reduce pain.</p>",
                },
            },
            {
                "title": {"_value": "Ibuprofen", "type": "text"},
                "link": [
                    {
                        "href": (
                            "https://medlineplus.gov/druginfo/meds/a682159.html"
                            "?utm_source=mplusconnect&utm_medium=service"
                        ),
                        "rel": "alternate",
                    }
                ],
                "summary": {
                    "type": "html",
                    "_value": (
                        "Prescription ibuprofen is used to relieve pain, tenderness, "
                        "swelling, and stiffness."
                    ),
                },
            },
        ]
    }
}


def test_pick_best_entry_prefers_druginfo_meds_page():
    best = _pick_best_entry(IBUPROFEN_FEED["feed"]["entry"], drug_name="ibuprofen")
    assert best is not None
    assert best["title"]["_value"] == "Ibuprofen"
    assert "/druginfo/meds/" in best["link"][0]["href"]


@patch("backend.services.evidence.medlineplus.set_cached")
@patch("backend.services.evidence.medlineplus.get_cached", return_value=None)
@patch("backend.services.evidence.medlineplus._resolve_rxcui", return_value="5640")
@patch("backend.services.evidence.medlineplus.requests.get")
def test_fetch_medlineplus_drug_by_rxcui(mock_get, _rxcui, _get_cached, _set_cached):
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = IBUPROFEN_FEED
    mock_get.return_value = response

    record = fetch_medlineplus_drug("ibuprofen")
    assert record is not None
    assert record["title"] == "Ibuprofen"
    assert record["reference_url"] == "https://medlineplus.gov/druginfo/meds/a682159.html"
    assert record["rxcui"] == "5640"
    assert record["is_drug_page"] is True
    # Summary may be stored for metadata but must not be required by callers.
    assert "summary_excerpt" in record

    params = mock_get.call_args.kwargs.get("params") or {}
    assert params.get("mainSearchCriteria.v.cs") == "2.16.840.1.113883.6.88"
    assert params.get("mainSearchCriteria.v.c") == "5640"
    assert params.get("knowledgeResponseType") == "application/json"


@patch("backend.services.evidence.medlineplus.set_cached")
@patch("backend.services.evidence.medlineplus.get_cached", return_value=None)
@patch("backend.services.evidence.medlineplus._resolve_rxcui", return_value=None)
@patch("backend.services.evidence.medlineplus.requests.get")
def test_fetch_medlineplus_drug_name_fallback(mock_get, _rxcui, _get_cached, _set_cached):
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = IBUPROFEN_FEED
    mock_get.return_value = response

    record = fetch_medlineplus_drug("ibuprofen")
    assert record is not None
    assert record["reference_url"].endswith("/druginfo/meds/a682159.html")

    params = mock_get.call_args.kwargs.get("params") or {}
    assert params.get("mainSearchCriteria.v.cs") == "2.16.840.1.113883.6.69"
    assert "mainSearchCriteria.v.c" not in params
    assert params.get("mainSearchCriteria.v.dn") == "ibuprofen"


@patch("backend.services.evidence.medlineplus.set_cached")
@patch("backend.services.evidence.medlineplus.get_cached", return_value=None)
@patch("backend.services.evidence.medlineplus._resolve_rxcui", return_value="5640")
@patch("backend.services.evidence.medlineplus.requests.get")
def test_fetch_medlineplus_drug_no_match(mock_get, _rxcui, _get_cached, _set_cached):
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = {"feed": {"entry": []}}
    mock_get.return_value = response

    assert fetch_medlineplus_drug("zzzz-not-a-drug") is None


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value={
        "title": "Ibuprofen",
        "document_title": "Ibuprofen",
        "reference_url": "https://medlineplus.gov/druginfo/meds/a682159.html",
        "rxcui": "5640",
    },
)
def test_collect_evidence_links_includes_medlineplus_for_followups(_mock_mp):
    evidence = _collect_evidence_links(
        medication="ibuprofen",
        ingredient="ibuprofen",
        question="What is this medication for?",
        packet={
            "setid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "ingredient": "ibuprofen",
            "title": "IBUPROFEN TABLET",
        },
        doc={
            "setid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "title": "IBUPROFEN TABLET",
        },
        label_excerpts={"indications": "Indicated for mild to moderate pain."},
    )
    mp = next((item for item in evidence if item.get("source") == "MedlinePlus"), None)
    assert mp is not None
    assert mp["section"] == "Patient drug information"
    assert mp["reference_url"] == "https://medlineplus.gov/druginfo/meds/a682159.html"
    assert any(item.get("source") == "FDA DailyMed" for item in evidence)


LISINOPRIL_PAGE_HTML = """
<html><body>
<section>
  <h2>IMPORTANT WARNING:</h2>
  <div class="section-body" id="section-warning">
    <p>Do not take lisinopril if you are pregnant. If you become pregnant
    while taking lisinopril, call your doctor immediately.
    Lisinopril may harm the fetus.</p>
  </div>
</section>
<section>
  <h2>Why is this medication prescribed?</h2>
  <div class="section-body">
    <p>Lisinopril is used to treat high blood pressure.</p>
  </div>
</section>
<ul>
  <li>tell your doctor if you are pregnant, plan to become pregnant, or
  are breast-feeding.</li>
</ul>
</body></html>
"""


def test_extract_medlineplus_pregnancy_text_from_important_warning():
    fields = extract_medlineplus_pregnancy_text(LISINOPRIL_PAGE_HTML)
    summary = (fields.get("pregnancy_summary") or "").lower()
    excerpt = (fields.get("pregnancy_excerpt") or "").lower()
    assert "do not take" in summary
    assert "pregnant" in summary
    assert "may harm the fetus" in summary
    assert "do not take" in excerpt or "may harm the fetus" in excerpt
    # Indication-only body must not be the pregnancy lead.
    assert "high blood pressure" not in excerpt


@patch("backend.services.evidence.medlineplus.set_cached")
@patch("backend.services.evidence.medlineplus.get_cached", return_value=None)
@patch("backend.services.evidence.medlineplus._fetch_drug_page_html")
def test_enrich_medlineplus_pregnancy_attaches_page_text(
    mock_page, _get_cached, _set_cached
):
    mock_page.return_value = LISINOPRIL_PAGE_HTML
    record = {
        "found": True,
        "title": "Lisinopril",
        "summary_excerpt": "Lisinopril treats high blood pressure.",
        "reference_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
        "database_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
        "is_drug_page": True,
    }
    enriched = enrich_medlineplus_pregnancy(record)
    assert enriched is not None
    assert "do not take" in (enriched.get("pregnancy_excerpt") or "").lower()
    assert "pregnant" in (enriched.get("pregnancy_summary") or "").lower()
    # Connect indication summary is preserved for non-pregnancy callers.
    assert "high blood pressure" in (enriched.get("summary_excerpt") or "").lower()


def test_extract_medlineplus_matching_text_finds_missed_dose():
    from backend.services.evidence.medlineplus import extract_medlineplus_matching_text

    html = """
    <p>If you miss a dose, take it as soon as you remember unless it is almost time
    for the next dose.</p>
    <p>This medicine treats high blood pressure.</p>
    """
    fields = extract_medlineplus_matching_text(
        html,
        (re.compile(r"miss(ed|ing)?", re.I),),
    )
    excerpt = fields.get("topic_excerpt") or ""
    assert "miss a dose" in excerpt.lower()
    assert "high blood pressure" not in excerpt.lower()


LISINOPRIL_MISSED_DOSE_HTML = """
<html><body>
<div class="section-body" id="section-6">
  <p>Take the missed dose as soon as you remember it. However, if it is almost time
  for the next dose, skip the missed dose and continue your regular dosing schedule.
  Do not take a double dose to make up for a missed one.</p>
</div>
</body></html>
"""


@patch("backend.services.evidence.medlineplus.write_topic_cache")
@patch("backend.services.evidence.medlineplus.read_topic_cache", return_value=None)
@patch("backend.services.evidence.medlineplus._fetch_drug_page_html")
def test_enrich_medlineplus_topic_ignores_empty_cache_and_refetches(
    mock_page, _read_cache, mock_write_cache
):
    mock_page.return_value = LISINOPRIL_MISSED_DOSE_HTML
    mock_write_cache.side_effect = lambda *args, **kwargs: {
        "cache_status": kwargs.get("outcome"),
        "retrieved_at": "2026-07-25T00:00:00+00:00",
        "source_url": kwargs.get("source_url"),
        "topic_summary": kwargs.get("topic_summary", ""),
        "topic_excerpt": kwargs.get("topic_excerpt", ""),
    }
    record = {
        "found": True,
        "title": "Lisinopril",
        "reference_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
        "database_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
        "is_drug_page": True,
    }
    enriched = enrich_medlineplus_topic(
        record,
        patterns=(re.compile(r"miss(?:ed)?(?: a)? dose", re.I),),
        cache_suffix="missed_dose",
    )
    assert enriched is not None
    excerpt = (enriched.get("topic_excerpt") or "").lower()
    assert "take the missed dose as soon as you remember" in excerpt
    assert enriched.get("topic_cache_status") == "success_with_content"
    mock_write_cache.assert_called_once()


def test_enrich_medlineplus_pregnancy_skips_when_already_present():
    record = {
        "found": True,
        "reference_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
        "pregnancy_excerpt": "Do not take if you are pregnant.",
        "pregnancy_summary": "Do not take if you are pregnant.",
    }
    enriched = enrich_medlineplus_pregnancy(record)
    assert enriched["pregnancy_excerpt"] == "Do not take if you are pregnant."


METHYLPREDNISOLONE_PAGE_HTML = """
<html><body>
<p>What special dietary instructions should I follow?</p>
<p>Your doctor may instruct you to follow a low-sodium, low-salt, potassium-rich,
or high-protein diet. Follow these directions.</p>
<p>Methylprednisolone may cause an upset stomach. Take methylprednisolone with
food or milk.</p>
</body></html>
"""


def test_extract_medlineplus_administration_text_prefers_take_with_food():
    fields = extract_medlineplus_administration_text(METHYLPREDNISOLONE_PAGE_HTML)
    excerpt = fields.get("administration_excerpt") or ""
    assert "Take methylprednisolone with food or milk" in excerpt
    assert "What special dietary instructions" not in excerpt


@patch("backend.services.evidence.medlineplus.set_cached")
@patch("backend.services.evidence.medlineplus.get_cached", return_value=None)
@patch("backend.services.evidence.medlineplus._fetch_drug_page_html")
def test_enrich_medlineplus_administration_attaches_page_text(
    mock_page, _get_cached, _set_cached
):
    mock_page.return_value = METHYLPREDNISOLONE_PAGE_HTML
    record = {
        "found": True,
        "title": "Methylprednisolone",
        "reference_url": "https://medlineplus.gov/druginfo/meds/a682795.html",
        "database_url": "https://medlineplus.gov/druginfo/meds/a682795.html",
        "is_drug_page": True,
    }
    enriched = enrich_medlineplus_administration(record)
    assert enriched is not None
    assert "with food or milk" in (enriched.get("administration_excerpt") or "").lower()


TRANDOLAPRIL_SIDE_EFFECTS_HTML = """
<html><body>
<div id="section-side-effects">
<h2>What side effects can this medication cause?</h2>
<p>Trandolapril may cause side effects. Tell your doctor if any of these symptoms are severe or do not go away:</p>
<ul>
<li>cough</li>
<li>dizziness</li>
<li>muscle pain</li>
</ul>
<p>Some side effects can be serious. If you experience any of these symptoms, call your doctor immediately:</p>
<ul>
<li>fainting</li>
</ul>
</div>
<h2>What should I know about storage and disposal of this medication?</h2>
</body></html>
"""


def test_extract_medlineplus_side_effects_text_lists_common_and_serious_items():
    fields = extract_medlineplus_side_effects_text(TRANDOLAPRIL_SIDE_EFFECTS_HTML)
    assert fields["side_effect_items"] == ["cough", "dizziness", "muscle pain"]
    assert fields["serious_side_effect_items"] == ["fainting"]
    options = side_effect_symptom_options(fields)
    assert any(item["label"] == "Dizziness" for item in options)
    assert any(item.get("serious") for item in options)


OPIOIDS_TOPIC_HTML = """
<html><body>
<h1>Opioids and Opioid Use Disorder</h1>
<h2>Start Here</h2>
<h2>What are opioids?</h2>
<h2>Common prescription opioids</h2>
<h2>Risks of opioid use</h2>
</body></html>
"""


def test_extract_medlineplus_health_topic_sections_skips_navigation_headings():
    fields = extract_medlineplus_health_topic_sections(OPIOIDS_TOPIC_HTML)
    assert fields["title"] == "Opioids and Opioid Use Disorder"
    assert "Start Here" not in fields["learn_topics"]
    assert "What are opioids?" in fields["learn_topics"]


@patch("backend.services.evidence.medlineplus._fetch_medlineplus_page_html")
def test_fetch_medlineplus_health_topic_returns_governed_payload(mock_fetch):
    mock_fetch.return_value = OPIOIDS_TOPIC_HTML
    record = fetch_medlineplus_health_topic(
        "https://medlineplus.gov/opioidsandopioidusedisorderoud.html"
    )
    assert record is not None
    assert record["found"] is True
    assert record["title"] == "Opioids and Opioid Use Disorder"
    assert record["learn_topics"]
    assert record["source_method"] == "medlineplus_api"
