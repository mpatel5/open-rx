"""Tests for MedlinePlus Connect drug evidence lookup."""

from __future__ import annotations

import os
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
    fetch_medlineplus_drug,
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
def test_collect_evidence_links_includes_medlineplus(_mock_mp):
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
