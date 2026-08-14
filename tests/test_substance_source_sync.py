"""Tests for governed substance-related official source synchronization."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest

from backend.services.knowledge.ingestion.source_registry import REGISTERED_SOURCES
from backend.services.knowledge.sources.http_client import GovernedHttpClient, HttpClientConfig
from backend.services.knowledge.sources.substance_related_risk.catalog import load_source_catalog
from backend.services.knowledge.sources.substance_related_risk.discovery import (
    discover_fda_safety_communications,
)
from backend.services.knowledge.sources.substance_related_risk.registry import load_registry
from backend.services.knowledge.sources.substance_related_risk.sync import sync_substance_source_catalog
from backend.services.knowledge.sources.substance_related_risk.validation import (
    assert_https_official_url,
    infer_media_type,
    registry_record_complete,
)
from backend.services.knowledge.substance_related_risk.evaluator import evaluate_substance_related_risk_criteria
from backend.services.knowledge.sources.screening.engine import ScreeningEngine
from backend.services.knowledge.sources.screening.registry import ScreeningInstrumentRegistry
from backend.services.reports.substance_related_risk_report import build_governed_substance_related_risk_report

_REPO_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE_ROOT = _REPO_ROOT / "tests" / "fixtures" / "substance_related_risk"


class _FixtureHttpClient(GovernedHttpClient):
    def __init__(self, fixtures: dict[str, bytes]) -> None:
        super().__init__(HttpClientConfig(require_https=True))
        self._fixtures = fixtures

    def get(self, url: str, *, params: dict | None = None):  # type: ignore[override]
        from backend.services.knowledge.sources.http_client import HttpResponse

        for key, body in self._fixtures.items():
            if key in url:
                media = "text/html"
                if url.endswith(".pdf"):
                    media = "application/pdf"
                return HttpResponse(
                    status_code=200,
                    headers={"content-type": media},
                    body=body,
                    url=url,
                )
        raise ValueError(f"fixture_missing_for_url:{url}")


@pytest.fixture
def fixture_catalog(tmp_path: Path) -> Path:
    catalog = json.loads(
        (
            _REPO_ROOT
            / "data/knowledge_sources/manifests/substance_related_risk/source_catalog_v1.json"
        ).read_text()
    )
    catalog["documents"] = [
        {
            "source_id": "fda_safety_comm_opioid_benzodiazepine_cns",
            "source_type": "fda/safety_communications",
            "publisher_key": "fda.gov",
            "publisher": "FDA",
            "title": "Opioid benzodiazepine communication",
            "official_source_url": "https://www.fda.gov/drugs/drug-safety-and-availability/fda-drug-safety-communication-fda-warns-about-serious-risks-and-death-when-combining-opioid-pain-or",
            "document_identifier": "opioid_benzodiazepine",
            "document_version": "2016-08-31",
            "license_status": "public_domain_us_government",
        },
        {
            "source_id": "cdc_opioid_clinical_guidance_index",
            "source_type": "cdc/opioid_guideline",
            "publisher_key": "cdc.gov",
            "publisher": "CDC",
            "title": "CDC opioid clinical guidance",
            "official_source_url": "https://www.cdc.gov/overdose-prevention/hcp/clinical-guidance/index.html",
            "document_identifier": "opioid_clinical_guidance_index",
            "document_version": "2022-11-04",
            "license_status": "public_domain_us_government",
        },
        {
            "source_id": "samhsa_find_help_referral_registry",
            "source_type": "samhsa/referral_resources",
            "publisher_key": "samhsa.gov",
            "publisher": "SAMHSA",
            "title": "SAMHSA Find Help",
            "official_source_url": "https://www.samhsa.gov/find-help",
            "document_identifier": "find_help",
            "document_version": "1.0.0",
            "registry_only": True,
            "license_status": "pending_review",
            "media_type": "text/html",
        },
    ]
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog))
    return path


def test_catalog_requires_https_official_domains():
    with pytest.raises(ValueError, match="substance_source_requires_https"):
        assert_https_official_url("http://www.fda.gov/example", publisher="fda.gov")
    with pytest.raises(ValueError, match="substance_source_official_domain_mismatch"):
        assert_https_official_url("https://example.test/page", publisher="fda.gov")


def test_fda_index_discovery_excludes_unrelated_pages():
    html = (_FIXTURE_ROOT / "fda_index.html").read_text()
    discovered = discover_fda_safety_communications(html)
    urls = {item["official_source_url"] for item in discovered}
    assert any("opioid-pain-or" in url for url in urls)
    assert any("gabapentin" in url for url in urls)
    assert not any("veterinary" in url for url in urls)


def test_infer_media_type_from_content_type_and_url():
    assert infer_media_type(content_type="text/html; charset=utf-8", url="https://www.fda.gov/page") == "text/html"
    assert infer_media_type(content_type=None, url="https://store.samhsa.gov/file.pdf") == "application/pdf"


def test_sync_downloads_html_and_registry_only_entries(tmp_path: Path, fixture_catalog: Path):
    fixtures = {
        "fda-drug-safety-communication": (_FIXTURE_ROOT / "fda_opioid_benzodiazepine.html").read_bytes(),
        "clinical-guidance/index.html": (_FIXTURE_ROOT / "cdc_clinical_guidance.html").read_bytes(),
    }
    registry_path = tmp_path / "registry.json"
    artifact_root = tmp_path / "artifacts"
    report = sync_substance_source_catalog(
        catalog_path=fixture_catalog,
        registry_path=registry_path,
        artifact_root=artifact_root,
        http_client=_FixtureHttpClient(fixtures),
        discover_fda=False,
    )
    assert len(report.downloaded) == 3
    assert not report.errors
    registry = load_registry(registry_path)
    assert len(registry["records"]) == 3
    for record in registry["records"]:
        assert record["review_status"] == "needs_review"
        assert record["active"] is False
        assert record["clinical_domain"] == "substance_related_risk"
        assert not registry_record_complete(record)
    referral = next(
        record for record in registry["records"] if record["source_id"] == "samhsa_find_help_referral_registry"
    )
    assert referral.get("registry_only") is True
    assert referral.get("local_artifact_path") is None


def test_sync_detects_duplicate_content_hash(tmp_path: Path, fixture_catalog: Path):
    body = (_FIXTURE_ROOT / "fda_opioid_benzodiazepine.html").read_bytes()
    fixtures = {
        "fda-drug-safety-communication": body,
        "clinical-guidance/index.html": body,
    }
    registry_path = tmp_path / "registry.json"
    report = sync_substance_source_catalog(
        catalog_path=fixture_catalog,
        registry_path=registry_path,
        artifact_root=tmp_path / "artifacts",
        http_client=_FixtureHttpClient(fixtures),
        discover_fda=False,
    )
    assert report.duplicates


def test_sync_skips_unchanged_content_on_second_run(tmp_path: Path, fixture_catalog: Path):
    fixtures = {
        "fda-drug-safety-communication": (_FIXTURE_ROOT / "fda_opioid_benzodiazepine.html").read_bytes(),
        "clinical-guidance/index.html": (_FIXTURE_ROOT / "cdc_clinical_guidance.html").read_bytes(),
    }
    client = _FixtureHttpClient(fixtures)
    registry_path = tmp_path / "registry.json"
    artifact_root = tmp_path / "artifacts"
    first = sync_substance_source_catalog(
        catalog_path=fixture_catalog,
        registry_path=registry_path,
        artifact_root=artifact_root,
        http_client=client,
        discover_fda=False,
    )
    second = sync_substance_source_catalog(
        catalog_path=fixture_catalog,
        registry_path=registry_path,
        artifact_root=artifact_root,
        http_client=client,
        discover_fda=False,
    )
    assert first.downloaded
    assert second.skipped


def test_new_source_types_registered():
    assert "fda_safety_communication" in REGISTERED_SOURCES
    assert "samhsa_tip_publication" in REGISTERED_SOURCES
    assert "samhsa_referral_resource" in REGISTERED_SOURCES


def test_no_sync_imports_in_patient_evaluation_or_reports():
    eval_source = inspect.getsource(evaluate_substance_related_risk_criteria)
    report_source = inspect.getsource(build_governed_substance_related_risk_report)
    assert "sync_substance_source_catalog" not in eval_source
    assert "sync_substance_source_catalog" not in report_source
    assert "GovernedHttpClient" not in eval_source


def test_taps_remains_inactive_after_sync_registry(tmp_path: Path):
    catalog = {
        "clinical_domain": "substance_related_risk",
        "documents": [
            {
                "source_id": "nida_taps2_landing",
                "source_type": "nida/taps",
                "publisher_key": "nida.nih.gov",
                "publisher": "NIDA",
                "title": "TAPS landing",
                "official_source_url": "https://nida.nih.gov/taps2",
                "document_identifier": "taps2",
                "document_version": "1.0.0",
                "instrument_id": "inst_nida_taps_v1",
                "license_status": "verified",
                "clinical_validation_status": "pending",
                "implementation_status": "metadata_only",
                "content_status": "withheld",
            }
        ],
    }
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(json.dumps(catalog))
    report = sync_substance_source_catalog(
        catalog_path=catalog_path,
        registry_path=tmp_path / "registry.json",
        artifact_root=tmp_path / "artifacts",
        http_client=_FixtureHttpClient({"taps2": b"<html><body>NIDA TAPS Tool</body></html>"}),
        discover_fda=False,
    )
    record = report.downloaded[0]
    assert record["instrument_id"] == "inst_nida_taps_v1"
    assert record["content_status"] == "withheld"
    instrument = ScreeningInstrumentRegistry().load("inst_nida_taps_v1")
    assert instrument is not None
    assert instrument.active is False
    assert "assist" not in instrument.title.lower()


def test_active_snapshot_is_guideline_taps_combined():
    active = json.loads((_REPO_ROOT / "data/knowledge_snapshots/active.json").read_text())
    assert active.get("active_snapshot_id") == "snap_2026_08_guideline_taps_combined_v1"
    assert active.get("active_policy_snapshot_id") == "clinical_policy_v1"


def test_catalog_loads_committed_manifest():
    catalog = load_source_catalog()
    assert catalog["clinical_domain"] == "substance_related_risk"
    assert len(catalog["documents"]) >= 12
