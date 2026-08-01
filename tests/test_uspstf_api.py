"""USPSTF Prevention TaskForce API client tests (offline fixtures)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.evidence.uspstf_api import (
    build_api_url,
    filter_recommendations,
    load_cached_payload,
    recommendations_for_patient,
    sync_recommendations,
)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "uspstf" / "prevention_taskforce_sample.json"


@pytest.fixture
def sample_payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_build_api_url_does_not_log_key_in_path_only():
    url = build_api_url("test-key-123")
    assert "key=test-key-123" in url
    assert url.startswith("https://data.uspreventiveservicestaskforce.org/api/json")


def test_filter_recommendations_age_and_sex(sample_payload):
    hits = filter_recommendations(sample_payload, age=50, sex="female", grades=["A", "B"])
    assert any(item["id"] == 1 for item in hits)

    tobacco_hits = filter_recommendations(
        sample_payload,
        age=30,
        tobacco=True,
        grades=["A"],
    )
    assert any(item["id"] == 2 for item in tobacco_hits)


def test_filter_recommendations_tobacco_risk(sample_payload):
    without = filter_recommendations(sample_payload, age=30, tobacco=False)
    with_tobacco = filter_recommendations(sample_payload, age=30, tobacco=True)
    assert not any(item["id"] == 2 for item in without)
    assert any(item["id"] == 2 for item in with_tobacco)


def test_sync_writes_cache_without_network(tmp_path, monkeypatch, sample_payload):
    def fake_fetch(url, *, etag=None, last_modified=None, timeout=120.0):
        return 200, {"ETag": '"abc"', "Last-Modified": "Mon, 01 Jan 2024 00:00:00 GMT"}, sample_payload

    monkeypatch.setenv("OPENRX_USPSTF_API_KEY", "fixture-key")
    monkeypatch.setattr("backend.services.evidence.uspstf_api._fetch_json", fake_fetch)

    result = sync_recommendations(cache_dir=tmp_path)
    assert result.status == "acquired"
    assert result.recommendation_count == 2
    assert load_cached_payload(tmp_path) == sample_payload
    assert (tmp_path / "meta.json").exists()
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["acquisition"]["tier"] == 1
    assert "copyright_notice_url" in meta["acquisition"]


def test_recommendations_for_patient_from_cache(tmp_path, sample_payload):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "recommendations.json").write_text(json.dumps(sample_payload), encoding="utf-8")
    (tmp_path / "meta.json").write_text("{}", encoding="utf-8")

    result = recommendations_for_patient(
        {"age": 50, "sex": "female"},
        cache_dir=tmp_path,
        grades=["A", "B"],
    )
    assert result is not None
    assert result["recommendation_count"] >= 1
    assert result["items"][0]["title_html"]
    assert "Preventive Services Task Force" in result["citation"]


def test_sync_not_modified(tmp_path, monkeypatch):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "meta.json").write_text(
        json.dumps({"etag": '"cached"', "recommendation_count": 2, "synced_at": "2026-01-01T00:00:00Z"}),
        encoding="utf-8",
    )
    (tmp_path / "recommendations.json").write_text("{}", encoding="utf-8")

    monkeypatch.setenv("OPENRX_USPSTF_API_KEY", "fixture-key")
    monkeypatch.setattr(
        "backend.services.evidence.uspstf_api._fetch_json",
        lambda *a, **k: (304, {"ETag": '"cached"'}, None),
    )

    result = sync_recommendations(cache_dir=tmp_path)
    assert result.status == "not_modified"
    assert result.recommendation_count == 2
