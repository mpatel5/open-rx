"""Tests for MotherToBaby + RAG reproductive evidence."""

import os
import tempfile
from unittest.mock import patch

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_mothertobaby.db")
os.environ["OPENRX_REFERENCES_DB"] = _REF_DB
os.environ["OPENRX_MOTHERTOBABY_CACHE_DB"] = os.path.join(
    tempfile.gettempdir(),
    "openrx_mothertobaby_cache_test.db",
)

from backend.services.evidence.condition_router import resolve_active_routes
from backend.services.evidence.mothertobaby import (
    _parse_fact_sheet,
    fetch_mothertobaby_record,
    lookup_mothertobaby_sheet,
    mothertobaby_rag_sources,
    resolve_mothertobaby_reference,
)
from backend.services.clinical.lactation_detection import detect_lactation_guidance
from backend.services.clinical.reproductive_safety_detection import build_reproductive_safety_report
from tests.med_fixtures import test_med as _med


LITHIUM_HTML = """
<p>This sheet is about exposure to lithium in pregnancy and while breastfeeding.</p>
<h2>Does taking lithium increase the chance of birth defects?</h2>
<p>Some studies suggest a small increase in the chance of heart defects with lithium.</p>
<h2>Breastfeeding while taking lithium:</h2>
<p>Lithium passes into the breast milk. Monitor the baby for restlessness or trouble feeding.</p>
"""

LISINOPRIL_HTML = """
<p>This sheet is about exposure to lisinopril in pregnancy and while breastfeeding.</p>
<h2>Does taking lisinopril increase the chance of birth defects?</h2>
<p>It's not known if lisinopril increases the chance of birth defects when taken
during the first trimester of pregnancy.</p>
<h2>Can taking lisinopril cause other pregnancy-related problems?</h2>
<p>When used after the first trimester, ACE inhibitors such as lisinopril can
cause low levels of amniotic fluid. This can lead to poor lung development and
kidney problems, and can cause fetal death. Talk with your healthcare provider
right away if you are pregnant and taking any ACE inhibitor, including lisinopril.</p>
<h2>Breastfeeding while taking lisinopril:</h2>
<p>Lisinopril passes into breast milk in small amounts.</p>
"""

LITHIUM_SHEET = {
    "title": {"rendered": "Lithium"},
    "slug": "lithium-pregnancy",
    "link": "https://mothertobaby.org/fact-sheets/lithium-pregnancy/",
    "modified_gmt": "2025-12-02T19:49:53+00:00",
    "content": {"rendered": LITHIUM_HTML},
}

LISINOPRIL_SHEET = {
    "title": {"rendered": "Lisinopril"},
    "slug": "lisinopril",
    "link": "https://mothertobaby.org/fact-sheets/lisinopril/",
    "modified_gmt": "2025-12-02T19:49:53+00:00",
    "content": {"rendered": LISINOPRIL_HTML},
}

LITHIUM_RECORD = _parse_fact_sheet(LITHIUM_SHEET)
LITHIUM_RECORD["found"] = True

MTX_RAG = {
    "source": "MotherToBaby",
    "reference_url": "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/",
    "document_title": "MotherToBaby: Methotrexate",
    "excerpt": "Methotrexate is not recommended in pregnancy.",
    "text": "Methotrexate is not recommended in pregnancy.",
    "similarity": 0.91,
    "guideline_id": "mothertobaby_methotrexate-pregnancy",
    "match_type": "guideline_rag",
}


def test_parse_mothertobaby_fact_sheet_sections():
    record = _parse_fact_sheet(LITHIUM_SHEET)
    assert "pregnancy and while breastfeeding" in record["intro_excerpt"]
    assert "heart defects" in record["pregnancy_summary"]
    assert "passes into the breast milk" in record["breastfeeding_summary"]
    assert record["reference_url"].endswith("lithium-pregnancy/")
    assert record["database_url"].endswith("lithium-pregnancy/")


def test_parse_lisinopril_prefers_amniotic_warning_over_soft_birth_defects_faq():
    record = _parse_fact_sheet(LISINOPRIL_SHEET)
    excerpt = (record.get("pregnancy_excerpt") or "").lower()
    summary = (record.get("pregnancy_summary") or "").lower()
    assert "amniotic" in summary
    assert "not known" in summary  # soft FAQ still in full summary
    assert "amniotic" in excerpt or "fetal death" in excerpt
    assert "not known" not in excerpt
    assert record["pregnancy_severity"] == "high"


def test_seed_catalog_maps_drugs_for_rag_indexing():
    mtx = lookup_mothertobaby_sheet("methotrexate")
    assert mtx is not None
    assert mtx["url"] == "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/"

    orencia = lookup_mothertobaby_sheet("orencia")
    assert orencia is not None
    assert "abatacept" in orencia["url"]

    sources = mothertobaby_rag_sources()
    assert len(sources) >= 200
    assert all(s["url"].startswith("https://mothertobaby.org/fact-sheets/") for s in sources)
    assert all(s["category"] == "Reproductive" for s in sources)
    assert any(s["guideline_id"].startswith("mothertobaby_") for s in sources)


def test_pregnancy_and_breastfeeding_routes_activate_from_patient_flags():
    pregnant_routes = {
        route["route_id"]
        for route in resolve_active_routes([], patient={"pregnant": True})
    }
    assert "pregnancy" in pregnant_routes

    bf_routes = {
        route["route_id"]
        for route in resolve_active_routes([], patient={"breastfeeding": True})
    }
    assert "breastfeeding" in bf_routes


@patch("backend.services.evidence.mothertobaby.set_cached")
@patch("backend.services.evidence.mothertobaby.get_cached", return_value=None)
@patch("backend.services.evidence.mothertobaby._search_sheets")
@patch("backend.services.evidence.mothertobaby._fetch_sheet_by_slug")
def test_fetch_mothertobaby_record_lithium(
    mock_fetch_slug,
    mock_search,
    _mock_get_cached,
    _mock_set_cached,
):
    mock_fetch_slug.side_effect = [LITHIUM_SHEET, None]
    mock_search.return_value = None

    record = fetch_mothertobaby_record("lithium")
    assert record is not None
    assert record["generic_name"] == "Lithium"
    assert record["pregnancy_summary"]
    assert record["breastfeeding_summary"]
    assert record["reference_url"] == "https://mothertobaby.org/fact-sheets/lithium-pregnancy/"
    assert record["database_url"] == "https://mothertobaby.org/fact-sheets/lithium-pregnancy/"


@patch("backend.services.clinical.lactation_detection.fetch_lactmed_record", return_value=None)
@patch("backend.services.clinical.lactation_detection.retrieve_reproductive_evidence", return_value=None)
@patch("backend.services.clinical.lactation_detection.fetch_mothertobaby_record", return_value=LITHIUM_RECORD)
def test_lactation_report_includes_mothertobaby_finding(_mock_fetch, _mock_rag, _mock_lactmed):
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg capsule", "lithium")]
    report = detect_lactation_guidance(meds, patient)
    hits = [item for item in report["findings"] if item.get("match_type") == "mothertobaby_record"]
    assert hits
    assert hits[0].get("mothertobaby", {}).get("database_url")
    assert all(item.get("match_type") != "lactation_rule" for item in report["findings"])
    assert all("Lactation safety catalog" not in str(item.get("source") or "") for item in report["findings"])


@patch(
    "backend.services.clinical.lactation_detection.fetch_lactmed_record",
    return_value={"found": True, "summary_of_use": "", "summary_excerpt": "", "alternate_drugs": []},
)
@patch("backend.services.clinical.lactation_detection.retrieve_reproductive_evidence", return_value=None)
@patch("backend.services.clinical.lactation_detection.fetch_mothertobaby_record", return_value=LITHIUM_RECORD)
def test_lactation_report_skips_lactmed_record_without_summary(_mock_fetch, _mock_rag, _mock_lactmed):
    report = detect_lactation_guidance([_med("Lithium 300 mg capsule", "lithium")], {"breastfeeding": True})
    assert all(item.get("match_type") != "lactmed_record" for item in report["findings"])
    assert any(item.get("match_type") == "mothertobaby_record" for item in report["findings"])


@patch("backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence", return_value=None)
@patch("backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record", return_value=LITHIUM_RECORD)
@patch("backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record", return_value=None)
def test_pregnancy_report_includes_mothertobaby_finding(_mock_mp, _mock_fetch, _mock_rag):
    patient = {"pregnant": True, "pregnancy_trimester": 1}
    meds = [_med("Lithium 300 mg capsule", "lithium")]
    report = build_reproductive_safety_report(meds, patient)
    hits = [item for item in report["findings"] if item.get("match_type") == "mothertobaby_record"]
    assert hits
    assert "heart defects" in hits[0]["recommendation"]


@patch("backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence", return_value=None)
@patch("backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record", return_value=None)
@patch("backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record", return_value=None)
def test_methotrexate_pregnancy_without_retrieved_sources_emits_nothing(_mock_mp, _mock_fetch, _mock_rag):
    report = build_reproductive_safety_report(
        [_med("Methotrexate 15 mg weekly", "methotrexate")],
        {"pregnant": True, "sex": "female"},
    )
    assert report["findings"] == []
    assert all(item.get("match_type") != "pregnancy_dose_rule" for item in report["findings"])
    assert all("Pregnancy dosing catalog" not in str(item.get("source") or "") for item in report["findings"])


@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=MTX_RAG,
)
def test_methotrexate_pregnancy_source_comes_from_rag(_mock_rag, _mock_mp, _mock_dailymed, _mock_mtb):
    """RAG is used when MotherToBaby live fetch and DailyMed concern are absent."""
    report = build_reproductive_safety_report(
        [_med("Methotrexate 15 mg weekly", "methotrexate")],
        {"pregnant": True, "sex": "female"},
    )
    hits = [item for item in report["findings"] if item.get("match_type") == "guideline_rag"]
    assert hits
    assert hits[0]["reference_url"] == "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/"
    assert hits[0].get("source") == "MotherToBaby"
    assert all(item.get("match_type") != "pregnancy_dose_rule" for item in report["findings"])
    assert all("catalog" not in str(item.get("source") or "").lower() for item in report["findings"])


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
)
def test_methotrexate_medlineplus_primary_still_lists_mothertobaby_catalog(
    mock_mp,
    mock_dm,
    _mock_mtb,
    _mock_rag,
):
    mock_dm.return_value = {
        "excerpt": "Use with caution in pregnancy.",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=abc",
        "setid": "abc",
        "ingredient": "methotrexate",
    }
    mock_mp.return_value = {
        "reference_url": "https://medlineplus.gov/druginfo/meds/a682019.html",
        "title": "Methotrexate",
        "pregnancy_excerpt": (
            "Methotrexate is contraindicated in pregnancy and causes fetal death."
        ),
    }
    report = build_reproductive_safety_report(
        [_med("Methotrexate 15 mg weekly", "methotrexate")],
        {"pregnant": True, "sex": "female"},
    )
    finding = report["findings"][0]
    assert finding.get("display_copy_source") == "medlineplus"
    urls = {
        str(item.get("reference_url") or item.get("url") or "")
        for item in finding.get("evidence") or []
        if isinstance(item, dict)
    }
    assert "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/" in urls
    assert finding.get("mothertobaby", {}).get("database_url") == (
        "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/"
    )


import pytest

from backend.services.ask_answer_grounding import collect_source_excerpts_for_ask
from backend.services.medication_question import _collect_evidence_links

# Representative catalog drugs — contract: reproductive Source links must include
# MotherToBaby even when the live WordPress API returns nothing.
REPRODUCTIVE_CATALOG_CONTRACT = [
    "methotrexate",
    "lisinopril",
    "lithium",
    "metformin",
    "amoxicillin",
    "adalimumab",
    "abatacept",
]


@pytest.mark.parametrize("ingredient", REPRODUCTIVE_CATALOG_CONTRACT)
def test_resolve_mothertobaby_reference_falls_back_to_catalog(monkeypatch, ingredient):
    monkeypatch.setattr(
        "backend.services.evidence.mothertobaby.fetch_mothertobaby_record",
        lambda *args, **kwargs: None,
    )
    sheet = lookup_mothertobaby_sheet(ingredient)
    assert sheet is not None, f"{ingredient} must exist in fact_sheets.json"
    resolved = resolve_mothertobaby_reference(ingredient)
    assert resolved is not None
    assert resolved["reference_url"] == sheet["url"]


@pytest.mark.parametrize("ingredient", REPRODUCTIVE_CATALOG_CONTRACT)
def test_medication_question_links_catalog_mtb_when_api_fails(monkeypatch, ingredient):
    monkeypatch.setattr(
        "backend.services.evidence.mothertobaby.fetch_mothertobaby_record",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
        lambda *args, **kwargs: None,
    )
    sheet = lookup_mothertobaby_sheet(ingredient)
    evidence = _collect_evidence_links(
        medication=ingredient,
        ingredient=ingredient,
        question=f"What should I know about pregnancy while taking {ingredient}?",
        packet={"setid": "abc", "ingredient": ingredient, "title": ingredient.upper()},
        doc={"setid": "abc", "title": ingredient.upper()},
        label_excerpts={"pregnancy": "Contraindicated in pregnancy."},
        question_id="pregnancy",
    )
    mtb = next((item for item in evidence if item.get("source") == "MotherToBaby"), None)
    assert mtb is not None
    assert mtb["reference_url"] == sheet["url"]


@pytest.mark.parametrize("ingredient", REPRODUCTIVE_CATALOG_CONTRACT)
def test_ask_answer_keeps_catalog_mtb_with_dailymed_excerpt(monkeypatch, ingredient):
    monkeypatch.setattr(
        "backend.services.ask_answer_grounding._fetch_live_excerpts",
        lambda **kwargs: None,
    )
    sheet = lookup_mothertobaby_sheet(ingredient)
    actions = [
        {
            "id": f"{ingredient}-preg",
            "medication": ingredient,
            "category": "pregnancy",
            "plain_language": f"{ingredient} is not safe during pregnancy.",
            "section": "contraindications",
            "evidence": [
                {
                    "source": "FDA DailyMed",
                    "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=abc",
                    "evidence_excerpt": f"{ingredient} is contraindicated in pregnant women.",
                    "section": "contraindications",
                },
            ],
            "mothertobaby": {"database_url": sheet["url"]},
        }
    ]
    excerpts = collect_source_excerpts_for_ask(
        question=f"Why is {ingredient} a concern in pregnancy?",
        actions=actions,
        fetch_missing=False,
    )
    sources = {item["source"] for item in excerpts}
    assert "FDA DailyMed" in sources
    assert "MotherToBaby" in sources
