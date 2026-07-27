"""Tests for MotherToBaby catalog sync."""

from __future__ import annotations

from unittest.mock import patch

from backend.services.evidence.mothertobaby_sync import (
    _aliases_from_title,
    _sheet_from_api_row,
    build_fact_sheet_catalog,
)


def test_aliases_from_title_extracts_generic_and_brand_names():
    aliases = _aliases_from_title("Abatacept (Orencia)")
    assert "abatacept" in aliases
    assert "orencia" in aliases


def test_sheet_from_api_row_builds_guideline_id_and_aliases():
    sheet = _sheet_from_api_row(
        {
            "slug": "methotrexate-pregnancy",
            "link": "https://mothertobaby.org/fact-sheets/methotrexate-pregnancy/",
            "title": {"rendered": "Methotrexate"},
            "modified_gmt": "2026-01-01T00:00:00+00:00",
        }
    )
    assert sheet is not None
    assert sheet["guideline_id"] == "mothertobaby_methotrexate-pregnancy"
    assert sheet["aliases"] == ["methotrexate"]


@patch("scripts.sync_mothertobaby.fetch_fact_sheet_rows")
def test_sync_mothertobaby_bumps_version_and_writes_catalog(mock_fetch, tmp_path, monkeypatch):
    mock_fetch.return_value = [
        {
            "slug": "lithium-pregnancy",
            "link": "https://mothertobaby.org/fact-sheets/lithium-pregnancy/",
            "title": {"rendered": "Lithium"},
            "modified_gmt": "2026-01-01T00:00:00+00:00",
        }
    ]

    catalog_path = tmp_path / "fact_sheets.json"
    catalog_path.write_text(
        '{"catalog_version": 2, "sheets": [], "sheet_count": 0}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("scripts.sync_mothertobaby.CATALOG_PATH", catalog_path)
    monkeypatch.setattr("scripts.sync_mothertobaby.maybe_reseed", lambda **_: None)

    summary = __import__("scripts.sync_mothertobaby", fromlist=["sync_mothertobaby"]).sync_mothertobaby()

    payload = __import__("json").loads(catalog_path.read_text(encoding="utf-8"))
    assert summary["sheet_count"] == 1
    assert payload["catalog_version"] == 3
    assert payload["source_type"] == "synced"
    assert payload["sheets"][0]["slug"] == "lithium-pregnancy"


def test_build_fact_sheet_catalog_preserves_sync_metadata():
    payload = build_fact_sheet_catalog(
        [
            {
                "slug": "lisinopril",
                "link": "https://mothertobaby.org/fact-sheets/lisinopril/",
                "title": {"rendered": "Lisinopril"},
            }
        ],
        existing={"catalog_version": 4},
    )
    assert payload["sheet_count"] == 1
    assert payload["source_id"] == "mothertobaby_api"
