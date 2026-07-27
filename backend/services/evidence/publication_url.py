"""Resolve official publication URLs for governed guideline documents."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_URL_PATTERN = re.compile(
    r"https?://[^\s\)\]>\"']+",
    re.IGNORECASE,
)
_DOI_PATTERN = re.compile(
    r"\bdoi:\s*(10\.\d{4,9}/[^\s\)\]>\"']+)",
    re.IGNORECASE,
)

_MIRROR_HOSTS = frozenset(
    {
        "www.ncbi.nlm.nih.gov",
        "ncbi.nlm.nih.gov",
        "pubmed.ncbi.nlm.nih.gov",
        "europepmc.org",
        "www.ncbi.nlm.nih.gov",
    }
)
_MIRROR_PATH_MARKERS = (
    "/pmc/articles/",
    "/books/nbk",
    "/pubmed/",
)

_PATIENT_EDUCATION_HOSTS = frozenset(
    {
        "www.niddk.nih.gov",
        "www.nhlbi.nih.gov",
        "www.heart.org",
    }
)

_DISQUALIFIED_SUBSTRINGS = (
    "terms-and-conditions",
    "geriatricscareonline.org/toc/",
    "/health-topics/",
    "/health-information/",
    "ginasthma.org/gina-reports/",
    "goldcopd.org/2025-gold-report/",
    "deprescribing.org",
    "deprescribingnetwork.ca",
    "geripal.org",
    "nursinghometoolkit.com",
)

_PUBLISHER_DOI_MARKERS = (
    "/doi/",
    "doi.org/",
    "academic.oup.com/",
    "diabetesjournals.org/care/article/",
    "ahajournals.org/doi/",
    "jacc.org/doi/",
    "acc.org/latest-in-cardiology/",
    "idsociety.org/practice-guideline/",
)


_DOI_CORE = re.compile(
    r"(10\.\d{4,9}/[A-Za-z0-9._\-;()/:]+)",
    re.IGNORECASE,
)
_DOI_URL = re.compile(
    r"https?://(?:dx\.)?doi\.org/([^\s\)\]>\"']+)",
    re.IGNORECASE,
)


def _trim_doi_suffix(suffix: str) -> str:
    """Trim PDF text-layer garbage glued onto an otherwise valid DOI suffix."""
    trimmed: list[str] = []
    for index, char in enumerate(suffix):
        if not (char.isalnum() or char in "._-;/()"):
            break
        if (
            index > 0
            and suffix[index - 1].isdigit()
            and char.isupper()
            and index + 1 < len(suffix)
            and suffix[index + 1].islower()
        ):
            break
        trimmed.append(char)
    return "".join(trimmed).rstrip("._-;/()")


def _canonical_doi(value: str) -> str:
    match = _DOI_CORE.search(value)
    if not match:
        return ""
    prefix, suffix = match.group(1).split("/", 1)
    return f"{prefix}/{_trim_doi_suffix(suffix)}"


def _canonicalize_publication_url(url: str) -> str:
    value = url.rstrip(".,;:)\"']>")
    doi_match = _DOI_URL.match(value)
    if doi_match:
        doi = _canonical_doi(doi_match.group(1))
        if doi:
            return f"https://doi.org/{doi}"
    if value.lower().startswith("doi:"):
        doi = _canonical_doi(value.split(":", 1)[1])
        if doi:
            return f"https://doi.org/{doi}"
    return value


def _clean_url_token(token: str) -> str:
    return _canonicalize_publication_url(token.rstrip(".,;:)\"']>"))


def _normalize_doi(value: str) -> str:
    text = str(value).strip()
    if not text:
        return ""
    if text.lower().startswith("doi:"):
        doi = _canonical_doi(text.split(":", 1)[1])
        return f"doi:{doi}" if doi else ""
    lowered = text.lower()
    if "doi.org/" in lowered:
        doi = _canonical_doi(lowered.split("doi.org/", 1)[1])
        return f"doi:{doi}" if doi else ""
    if "/doi/" in lowered:
        doi = _canonical_doi(lowered.split("/doi/", 1)[1])
        return f"doi:{doi}" if doi else ""
    doi = _canonical_doi(text)
    return f"doi:{doi}" if doi else ""


def is_disqualified_provenance_url(url: str | None) -> bool:
    if not url:
        return True
    value = _clean_url_token(str(url).strip())
    if not value:
        return True
    if value.lower().startswith("doi:"):
        return False
    if not value.startswith("http"):
        return True

    parsed = urlparse(value)
    host = parsed.netloc.lower()
    path = (parsed.path or "").rstrip("/")
    if host in _PATIENT_EDUCATION_HOSTS:
        return True
    if host in _MIRROR_HOSTS:
        return True
    if any(marker in path for marker in _MIRROR_PATH_MARKERS):
        return True
    if not path and "/doi/" not in value.lower() and "doi.org/" not in value.lower():
        return True
    lowered = value.lower()
    return any(marker in lowered for marker in _DISQUALIFIED_SUBSTRINGS)


def classify_invalid_source_url(url: str | None) -> str | None:
    """Return an invalid-url reason code, or None when the URL looks acceptable."""
    if not url:
        return "missing"
    value = _clean_url_token(str(url).strip())
    lowered = value.lower()
    if is_disqualified_provenance_url(value):
        if "creativecommons.org/licenses" in lowered:
            return "license_url"
        if any(host in lowered for host in _PATIENT_EDUCATION_HOSTS):
            return "patient_education_page"
        if any(marker in lowered for marker in _MIRROR_PATH_MARKERS) or "ncbi.nlm.nih.gov/pmc" in lowered:
            return "unrelated_referenced_url"
        if any(
            marker in lowered
            for marker in (
                "elsevier.com/books-and-journals",
                "aan.com/guidelines",
                "cebm.brown.edu",
                "ckdpc.org/risk-models",
            )
        ):
            return "generic_publisher_homepage"
        if any(marker in lowered for marker in ("openmeta", "nursinghometoolkit", "deprescribing")):
            return "software_tool_url"
        return "generic_publisher_homepage"
    if value.lower().startswith("doi:") or "doi.org/" in lowered:
        doi = _normalize_doi(value)
        if not doi or "/" not in doi.replace("doi:", "", 1):
            return "malformed_doi"
    if "risk-models" in lowered or "risk-calculator" in lowered:
        return "risk_calculator"
    return None


def _score_publication_url(url: str, *, page_number: int) -> int:
    value = _clean_url_token(url)
    if is_disqualified_provenance_url(value):
        return -1

    score = 0
    if page_number <= 2:
        score += 40
    elif page_number <= 5:
        score += 20

    lowered = value.lower()
    if "/doi/" in lowered or "doi.org/" in lowered:
        score += 100
    if any(marker in lowered for marker in _PUBLISHER_DOI_MARKERS):
        score += 60
    if lowered.endswith(".pdf"):
        score += 10
    if "supplement" in lowered or "/issue/" in lowered:
        score -= 20
    return score


def _extract_pdf_page_texts(pdf_path: Path, *, max_pages: int = 5) -> list[str]:
    try:
        import fitz  # PyMuPDF

        doc = fitz.open(pdf_path)
        try:
            return [page.get_text() or "" for page in doc[:max_pages]]
        finally:
            doc.close()
    except Exception:
        pass

    try:
        import pypdf

        reader = pypdf.PdfReader(str(pdf_path))
        return [(page.extract_text() or "") for page in reader.pages[:max_pages]]
    except Exception:
        return []


def extract_official_publication_from_pdf(pdf_path: Path | str | None) -> tuple[str | None, str | None]:
    details = extract_publication_details_from_pdf(pdf_path)
    return details.get("originalSourceUrl"), details.get("doi")


def extract_publication_details_from_pdf(pdf_path: Path | str | None) -> dict[str, Any]:
    """Return publication URL, DOI, page, and extraction context from PDF text."""
    empty: dict[str, Any] = {
        "originalSourceUrl": None,
        "doi": None,
        "pdfExtractionPage": None,
        "extractionContext": None,
    }
    if not pdf_path:
        return empty

    path = Path(pdf_path)
    if not path.exists() or path.suffix.lower() != ".pdf":
        return empty

    page_texts = _extract_pdf_page_texts(path)
    if not page_texts:
        return empty

    best_url: str | None = None
    best_score = -1
    best_page = None
    seen_dois: list[str] = []

    for page_number, text in enumerate(page_texts, start=1):
        for match in _URL_PATTERN.findall(text):
            url = _clean_url_token(match)
            score = _score_publication_url(url, page_number=page_number)
            if score > best_score:
                best_score = score
                best_url = url
                best_page = page_number

        for match in _DOI_PATTERN.findall(text):
            doi = _normalize_doi(match)
            if doi and page_number <= 3:
                seen_dois.append(doi)

    doi = seen_dois[0] if seen_dois else ""
    if best_url and not is_disqualified_provenance_url(best_url):
        resolved_doi = _normalize_doi(best_url) or doi
        context = best_url
        if best_page and best_page <= len(page_texts):
            snippet = page_texts[best_page - 1].replace("\n", " ").strip()
            if len(snippet) > 180:
                snippet = snippet[:177] + "..."
            context = snippet
        return {
            "originalSourceUrl": best_url,
            "doi": resolved_doi or None,
            "pdfExtractionPage": best_page,
            "extractionContext": context,
        }

    if doi:
        return {
            "originalSourceUrl": doi,
            "doi": doi,
            "pdfExtractionPage": 1,
            "extractionContext": doi,
        }
    return empty


def resolve_pdf_path(local_pdf: str | None, repo_root: Path) -> Path | None:
    if not local_pdf:
        return None
    candidate = Path(local_pdf)
    if not candidate.is_absolute():
        candidate = repo_root / candidate
    return candidate if candidate.exists() and candidate.suffix.lower() == ".pdf" else None
