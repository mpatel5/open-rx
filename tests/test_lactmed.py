"""Tests for LactMed integration."""

import os
import tempfile
from unittest.mock import patch

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_lactmed.db")
os.environ["OPENRX_REFERENCES_DB"] = _REF_DB
os.environ["OPENRX_LACTMED_CACHE_DB"] = os.path.join(tempfile.gettempdir(), "openrx_lactmed_cache_test.db")

from backend.services.evidence.lactmed import _parse_lactmed_html, fetch_lactmed_record
from backend.services.clinical.lactation_detection import detect_lactation_guidance
from tests.med_fixtures import test_med as _med


SAMPLE_HTML = """
<h1>Lithium</h1>
<p class="small">Last Revision: June 15, 2026.</p>
<h3>Summary of Use during Lactation</h3>
<p>Lithium may be used in mothers of full-term infants who are willing and able to monitor their infants.</p>
<h3>Alternate Drugs to Consider</h3>
<p>(Bipolar Disorder) Divalproex, Olanzapine, Quetiapine</p>
<h3>References</h3>
"""

LITHIUM_RECORD = _parse_lactmed_html(SAMPLE_HTML, accession_id="NBK501153", title="Lithium")
LITHIUM_RECORD["found"] = True


def test_parse_lactmed_html_sections():
    record = _parse_lactmed_html(SAMPLE_HTML, accession_id="NBK501153", title="Lithium")
    assert "full-term infants" in record["summary_of_use"]
    assert "Divalproex" in record["alternate_drugs"]
    assert record["reference_url"].endswith("NBK501153/")


@patch("backend.services.evidence.lactmed.set_cached")
@patch("backend.services.evidence.lactmed.get_cached", return_value=None)
@patch("backend.services.evidence.lactmed._esummary_accession", return_value=("NBK501153", "Lithium"))
@patch("backend.services.evidence.lactmed._esearch_lactmed_chapter_id", return_value="501153")
@patch("backend.services.evidence.lactmed.requests.get")
def test_fetch_lactmed_record_lithium(mock_get, _mock_esearch, _mock_esummary, _mock_get_cached, _mock_set_cached):
    mock_get.return_value.text = SAMPLE_HTML
    mock_get.return_value.raise_for_status = lambda: None

    record = fetch_lactmed_record("lithium")
    assert record is not None
    assert record["generic_name"].lower() == "lithium"
    assert record["summary_of_use"]
    assert record["reference_url"]


@patch("backend.services.clinical.lactation_detection.fetch_lactmed_record", return_value=LITHIUM_RECORD)
def test_lactation_report_includes_lactmed_finding(_mock_fetch):
    patient = {"breastfeeding": True}
    meds = [_med("Lithium 300 mg capsule", "lithium")]
    report = detect_lactation_guidance(meds, patient)
    lactmed_hits = [item for item in report["findings"] if item.get("match_type") == "lactmed_record"]
    assert lactmed_hits
    assert lactmed_hits[0].get("lactmed", {}).get("alternate_drugs")
