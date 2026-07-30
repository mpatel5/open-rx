"""Tests for CPIC reference sync script."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cpic_fixture_recs():
    return {
        "2670": [
            {
                "id": 1,
                "guidelineid": 100416,
                "drugrecommendation": "Avoid codeine use because of potential for serious toxicity.",
                "classification": "Strong",
                "phenotypes": {"CYP2D6": "Poor Metabolizer"},
                "allelestatus": {},
                "lookupkey": {"CYP2D6": "Poor Metabolizer"},
            },
            {
                "id": 2,
                "guidelineid": 100416,
                "drugrecommendation": "Avoid codeine use because of potential for serious toxicity.",
                "classification": "Strong",
                "phenotypes": {"CYP2D6": "Ultrarapid Metabolizer"},
                "allelestatus": {},
                "lookupkey": {"CYP2D6": "Ultrarapid Metabolizer"},
            },
        ],
        "32968": [
            {
                "id": 3,
                "guidelineid": 100000,
                "drugrecommendation": "Use prasugrel or ticagrelor if no contraindication.",
                "classification": "Strong",
                "phenotypes": {"CYP2C19": "Poor Metabolizer"},
                "allelestatus": {},
                "lookupkey": {},
            }
        ],
        "2556": [
            {
                "id": 4,
                "guidelineid": 100001,
                "drugrecommendation": "Consider a lower starting dose.",
                "classification": "Moderate",
                "phenotypes": {"CYP2C19": "Poor Metabolizer"},
                "allelestatus": {},
                "lookupkey": {},
            }
        ],
        "1256": [
            {
                "id": 5,
                "guidelineid": 100002,
                "drugrecommendation": "Reduce starting dose.",
                "classification": "Strong",
                "phenotypes": {"TPMT": "Intermediate Metabolizer"},
                "allelestatus": {},
                "lookupkey": {},
            }
        ],
        "190521": [
            {
                "id": 6,
                "guidelineid": 100421,
                "drugrecommendation": "Abacavir is not recommended",
                "classification": "Strong",
                "phenotypes": {},
                "allelestatus": {"HLA-B": "HLA-B*57:01 positive"},
                "lookupkey": {"HLA-B": "*57:01 positive"},
            }
        ],
        "2002": [
            {
                "id": 7,
                "guidelineid": 100422,
                "drugrecommendation": "Avoid carbamazepine and oxcarbazepine.",
                "classification": "Strong",
                "phenotypes": {},
                "allelestatus": {"HLA-B": "HLA-B*15:02 positive"},
                "lookupkey": {"HLA-B": "*15:02 positive"},
            }
        ],
    }


def test_sync_cpic_builds_rules(tmp_path, cpic_fixture_recs):
    catalog = tmp_path / "cpic_pharmacogenomics.json"
    catalog.write_text(json.dumps({"catalog_version": 1, "rules": []}))

    mapping = ROOT / "data/reference/sync/cpic_sync_mapping.json"

    def fake_fetch(api_base, rxnorm_id):
        return cpic_fixture_recs[rxnorm_id]

    with patch("scripts.sync_cpic.CATALOG_PATH", catalog), patch(
        "scripts.sync_cpic.MAPPING_PATH", mapping
    ), patch("scripts.sync_cpic.fetch_guidelines", return_value={
        100416: {"id": 100416, "name": "CYP2D6 and Codeine", "url": "https://cpicpgx.org/guidelines/"},
        100000: {"id": 100000, "name": "CYP2C19 and Clopidogrel", "url": "https://cpicpgx.org/guidelines/"},
        100001: {"id": 100001, "name": "CYP2C19 and Citalopram", "url": "https://cpicpgx.org/guidelines/"},
        100002: {"id": 100002, "name": "TPMT and Azathioprine", "url": "https://cpicpgx.org/guidelines/"},
        100421: {"id": 100421, "name": "HLA-B and Abacavir", "url": "https://cpicpgx.org/guidelines/"},
        100422: {"id": 100422, "name": "HLA-B and Carbamazepine", "url": "https://cpicpgx.org/guidelines/"},
    }), patch("scripts.sync_cpic.fetch_drug_recommendations", side_effect=fake_fetch), patch(
        "scripts.sync_cpic.maybe_reseed"
    ):
        from scripts.sync_cpic import sync_cpic

        summary = sync_cpic(dry_run=False)

    payload = json.loads(catalog.read_text())
    assert summary["rule_count"] == 7
    clopidogrel = next(r for r in payload["rules"] if r["rule_id"] == "pgx_cyp2c19_poor_metabolizer_clopidogrel")
    assert clopidogrel["action"] == "switch_therapy"
    assert "prasugrel" in clopidogrel["how_to_adjust"].lower()
