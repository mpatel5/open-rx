"""
Family #13 therapeutic alternatives — evidence-backed rows only.

Static swap-rule catalogs are removed. Alternatives must be attached upstream
from DailyMed, MedlinePlus, LactMed, MotherToBaby, or governed evidence.
"""

from __future__ import annotations

from urllib.parse import urlparse

from backend.services.normalization.matcher import med_classes

_ALLOWED_EVIDENCE_HOST_SUFFIXES = (
    "dailymed.nlm.nih.gov",
    "medlineplus.gov",
    "mothertobaby.org",
    "ncbi.nlm.nih.gov",
    "lactmed.nlm.nih.gov",
)


def _normalize(value: str | None) -> str:
    return (value or "").strip().lower()


def _http_reference_url(value: str | None) -> str | None:
    url = str(value or "").strip()
    return url if url.startswith("http") else None


def _allowed_evidence_url(url: str | None) -> bool:
    parsed = urlparse(url or "")
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    host = parsed.netloc.lower().removeprefix("www.")
    return any(host == suffix or host.endswith(f".{suffix}") for suffix in _ALLOWED_EVIDENCE_HOST_SUFFIXES)


def is_evidence_backed_alternative(entry: dict) -> bool:
    """True when an alternative row cites an allowed retrieved evidence URL."""
    if not entry:
        return False
    if _allowed_evidence_url(_http_reference_url(entry.get("reference_url") or entry.get("url"))):
        return True
    for item in entry.get("evidence") or []:
        if _allowed_evidence_url(
            _http_reference_url(item.get("reference_url") or item.get("url") or item.get("source_url"))
        ):
            return True
    return False


def suggest_therapeutic_alternatives(
    finding: dict,
    *,
    medication: str,
    display_name: str | None = None,
    drug_classes: list[str] | None = None,
    patient: dict | None = None,
    egfr: float | None = None,
    catalog: dict | None = None,
) -> list[dict]:
    """Static catalog swap rules are disabled — use evidence-backed preattached rows only."""
    del finding, medication, display_name, drug_classes, patient, egfr, catalog
    return []


def drug_classes_for_medication(
    medication: str,
    medications: list[dict] | None,
) -> list[str]:
    med_key = _normalize(medication)
    for med in medications or []:
        if med.get("status") not in (None, "found"):
            continue
        names = {
            _normalize(med.get("generic_name")),
            _normalize(med.get("raw_name")),
        }
        names.update(_normalize(item) for item in (med.get("related") or {}).get("IN") or [])
        if med_key in names or any(med_key in name or name in med_key for name in names if name):
            return list(med_classes(med))
    return []
