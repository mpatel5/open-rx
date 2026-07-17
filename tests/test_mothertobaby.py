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
)
from backend.services.safety.lactation import check_lactation_safety
from backend.services.safety.pregnancy_dosing import check_pregnancy_dosing
from tests.med_fixtures import test_med as _med


LITHIUM_HTML = """
<p>This sheet is about exposure to lithium in pregnancy and while breastfeeding.</p>
<h2>Does taking lithium increase the chance of birth defects?</h2>
<p>Some studies suggest a small increase in the chance of heart defects with lithium.</p>
<h2>Breastfeeding while taking lithium:</h2>
<p>Lithium passes into the breast milk. Monitor the baby for restlessness or trouble feeding.</p>
"""

LITHIUM_SHEET = {
    "title": {"rendered": "Lithium"},
    "slug": "lithium-pregnancy",
    "link": "https://mothertobaby.org/fact-sheets/lithium-pregnancy/",
    "modified_gmt": "2025-12-02T19:49:53+00:00",
    "content": {"rendered": LITHIUM_HTML},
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


@patch("backend.services.safety.lactation.retrieve_reproductive_evidence", return_value=None)
@patch("backend.services.safety.lactation.fetch_mothertobaby_record", return_value=LITHIUM_RECORD)
def test_lactation_report_includes_mothertobaby_finding(_mock_fetch, _mock_rag):
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg capsule", "lithium")]
    report = check_lactation_safety(meds, patient)
    hits = [item for item in report["findings"] if item.get("match_type") == "mothertobaby_record"]
    assert hits
    assert hits[0].get("mothertobaby", {}).get("database_url")
    assert all(item.get("match_type") != "lactation_rule" for item in report["findings"])
    assert all("Lactation safety catalog" not in str(item.get("source") or "") for item in report["findings"])


@patch("backend.services.safety.pregnancy_dosing.retrieve_reproductive_evidence", return_value=None)
@patch("backend.services.safety.pregnancy_dosing.fetch_mothertobaby_record", return_value=LITHIUM_RECORD)
def test_pregnancy_report_includes_mothertobaby_finding(_mock_fetch, _mock_rag):
    patient = {"pregnant": True, "pregnancy_trimester": 1}
    meds = [_med("Lithium 300 mg capsule", "lithium")]
    report = check_pregnancy_dosing(meds, patient)
    hits = [item for item in report["findings"] if item.get("match_type") == "mothertobaby_record"]
    assert hits
    assert "heart defects" in hits[0]["recommendation"]


@patch("backend.services.safety.pregnancy_dosing.retrieve_reproductive_evidence", return_value=None)
@patch("backend.services.safety.pregnancy_dosing.fetch_mothertobaby_record", return_value=None)
def test_methotrexate_pregnancy_without_retrieved_sources_emits_nothing(_mock_fetch, _mock_rag):
    report = check_pregnancy_dosing(
        [_med("Methotrexate 15 mg weekly", "methotrexate")],
        {"pregnant": True, "sex": "female"},
    )
    assert report["findings"] == []
    assert all(item.get("match_type") != "pregnancy_dose_rule" for item in report["findings"])
    assert all("Pregnancy dosing catalog" not in str(item.get("source") or "") for item in report["findings"])


@patch(
    "backend.services.safety.pregnancy_dosing.retrieve_reproductive_evidence",
    return_value=MTX_RAG,
)
def test_methotrexate_pregnancy_source_comes_from_rag(_mock_rag):
    report = check_pregnancy_dosing(
        [_med("Methotrexate 15 mg weekly", "methotrexate")],
        {"pregnant": True, "sex": "female"},
    )
    hits = [item for item in report["findings"] if item.get("match_type") == "guideline_rag"]
    assert hits
    assert hits[0]["reference_url"] == "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/"
    assert hits[0].get("source") == "MotherToBaby"
    assert all(item.get("match_type") != "pregnancy_dose_rule" for item in report["findings"])
    assert all("catalog" not in str(item.get("source") or "").lower() for item in report["findings"])
