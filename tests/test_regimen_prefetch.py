"""Tests for unified regimen evidence prefetch."""

from unittest.mock import patch

from backend.pipeline.regimen_prefetch import prefetch_regimen_evidence


@patch("backend.pipeline.regimen_prefetch.prefetch_openfda_label_sections")
@patch("backend.pipeline.regimen_prefetch.warm_names")
@patch("backend.pipeline.regimen_prefetch._fetch_drug_evidence")
@patch("backend.pipeline.regimen_prefetch.get_medlineplus_drug_cached")
def test_prefetch_regimen_evidence_builds_caches(
    mock_medlineplus,
    mock_fetch_evidence,
    mock_warm_names,
    mock_prefetch_openfda,
):
    mock_warm_names.return_value = {"warmed": 1, "skipped": 0, "errors": 0, "summaries": []}
    mock_fetch_evidence.return_value = (
        {"primary_match": {"setid": "abc"}, "alternative_matches": []},
        {"rash": 2},
        {"sections": {"warnings": "test"}, "_reference_url": "https://example.org"},
    )
    mock_medlineplus.return_value = {"url": "https://medlineplus.gov/metformin"}

    medications = [
        {
            "status": "found",
            "generic_name": "Metformin",
            "raw_name": "metformin 500mg",
            "related": {"IN": ["metformin"]},
            "rxcui": "6809",
        },
    ]
    patient = {"age": 58, "allergies": ["penicillin"]}

    result = prefetch_regimen_evidence(
        medications,
        patient,
        warm_sqlite=True,
        include_medlineplus=True,
    )

    assert "metformin" in result.dailymed_cache
    assert result.dailymed_cache["metformin"]["primary_match"]["setid"] == "abc"
    assert "metformin" in result.label_sections_cache
    assert "metformin" in result.adverse_events_cache
    assert "metformin" in result.medlineplus_cache
    mock_warm_names.assert_called_once()
    mock_prefetch_openfda.assert_called_once()
    assert mock_fetch_evidence.call_count >= 1
    assert mock_medlineplus.call_count >= 1
