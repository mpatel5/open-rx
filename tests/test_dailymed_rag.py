"""DailyMed URL resolution and RAG source packaging."""

from backend.services.evidence.dailymed import (
    dailymed_drug_info_url,
    dailymed_rag_sources,
    normalize_dailymed_reference_url,
)


def test_dailymed_drug_info_url_is_setid_specific():
    url = dailymed_drug_info_url("dbdb7903-0991-413d-b1ad-ab0f1ae2d8f4")
    assert url == (
        "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?"
        "setid=dbdb7903-0991-413d-b1ad-ab0f1ae2d8f4"
    )
    assert dailymed_drug_info_url(None) is None
    assert dailymed_drug_info_url("fixture-acetaminophen") is None


def test_normalize_prefers_setid_over_search_or_fixture():
    url = normalize_dailymed_reference_url(
        setid="230d66fc-f62c-42a6-adb3-0a0f879c8ad4",
        reference_url="https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=all&query=albuterol",
        ingredient="albuterol",
    )
    assert "drugInfo.cfm?setid=230d66fc-f62c-42a6-adb3-0a0f879c8ad4" in url


def test_dailymed_rag_sources_use_druginfo_urls():
    sources = dailymed_rag_sources()
    assert isinstance(sources, list)
    for item in sources:
        assert item["url"].startswith(
            "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid="
        )
        assert item["category"] == "FDA Label"
        assert item["guideline_id"].startswith("dailymed_")
        assert item.get("raw_text")
        assert "/fixture/" not in item["url"]
        assert "search.cfm" not in item["url"]
