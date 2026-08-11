"""Tests for substance manual intake Knowledge Management dashboard."""

from __future__ import annotations

import json
from pathlib import Path

from backend.services.knowledge.substance_source_dashboard import (
    get_substance_intake_record,
    list_substance_intake_for_dashboard,
)
from backend.services.knowledge.sources.substance_related_risk.manual_intake import import_substance_source_manual

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_PDF = _REPO_ROOT / "tests/fixtures/substance_related_risk/manual/cdc_opioid_guideline_fixture.pdf"
_CDC_URL = "https://www.cdc.gov/overdose-prevention/hcp/clinical-guidance/index.html"


def test_dashboard_lists_manual_intake_records(tmp_path: Path):
    registry_path = tmp_path / "registry.json"
    import_substance_source_manual(
        file_path=_FIXTURE_PDF,
        source_url=_CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        publication_date="2022-11-04",
        registry_path=registry_path,
        artifact_root=tmp_path / "artifacts",
    )
    payload = list_substance_intake_for_dashboard(registry_path=registry_path)
    assert payload["summary"]["manual"] == 1
    record = payload["records"][0]
    detail = get_substance_intake_record(record["sourceId"], registry_path=registry_path)
    assert detail["officialSourceUrl"] == _CDC_URL
    assert detail["licenseStatus"] == "public_domain_us_government"
    assert detail["evidenceAdmissionStatus"] == "manual_intake_pending"
    assert detail["active"] is False


def test_dashboard_summary_counts_manual_records(tmp_path: Path):
    registry_path = tmp_path / "registry.json"
    import_substance_source_manual(
        file_path=_FIXTURE_PDF,
        source_url=_CDC_URL,
        publisher="CDC",
        source_type="cdc_guideline",
        registry_path=registry_path,
        artifact_root=tmp_path / "artifacts",
    )
    payload = list_substance_intake_for_dashboard(
        import_method="manual",
        registry_path=registry_path,
    )
    assert payload["summary"]["manual"] == 1
    assert payload["records"][0]["importMethod"] == "manual"
    assert payload["records"][0]["contentHash"]
