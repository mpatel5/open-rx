"""Tests for PDF-only official publication URL resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services.evidence.publication_url import (
    _canonicalize_publication_url,
    extract_official_publication_from_pdf,
    is_disqualified_provenance_url,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_beers_pdf_prefers_wiley_publication_url():
    pdf = REPO_ROOT / "Guidelines/medication_safety/ags/beers_criteria_2023/source.pdf"
    if not pdf.exists():
        pytest.skip("Beers PDF fixture not present")

    original_url, doi = extract_official_publication_from_pdf(pdf)

    assert original_url
    assert "agsjournals.onlinelibrary.wiley.com/doi/10.1111/jgs.18372" in original_url
    assert "ncbi.nlm.nih.gov/pmc" not in (original_url or "")
    assert doi == "doi:10.1111/jgs.18372"


def test_disqualified_urls_reject_mirrors_and_patient_education():
    assert is_disqualified_provenance_url("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10586187/")
    assert is_disqualified_provenance_url("https://www.heart.org/en/health-topics/atrial-fibrillation")
    assert not is_disqualified_provenance_url("https://agsjournals.onlinelibrary.wiley.com/doi/10.1111/jgs.18372")


def test_canonicalize_doi_url_strips_pdf_garbage_suffix():
    raw = "https://doi.org/10.1002/phar.70181Societylogo"
    assert _canonicalize_publication_url(raw) == "https://doi.org/10.1002/phar.70181"


def test_beta_lactam_pdf_publication_url():
    pdf = REPO_ROOT / "Guidelines/infectious/idsa/beta_lactam_dose_individualization_2026/source.pdf"
    if not pdf.exists():
        pytest.skip("beta-lactam PDF fixture not present")

    original_url, doi = extract_official_publication_from_pdf(pdf)

    assert original_url == "https://doi.org/10.1002/phar.70181"
    assert doi == "doi:10.1002/phar.70181"


def test_missing_pdf_returns_none():
    original_url, doi = extract_official_publication_from_pdf("/does/not/exist.pdf")
    assert original_url is None
    assert doi is None
