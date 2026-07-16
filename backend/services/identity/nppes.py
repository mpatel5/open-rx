"""NPI verification against the public CMS NPPES registry."""

from __future__ import annotations

import re

import requests

NPPES_URL = "https://npiregistry.cms.hhs.gov/api/"
_NPI_RE = re.compile(r"^\d{10}$")


def normalize_npi(value: str | None) -> str | None:
    digits = re.sub(r"\D", "", value or "")
    return digits if _NPI_RE.match(digits) else None


def lookup_npi(npi: str, *, timeout: float = 8.0) -> dict:
    """Return a normalized verification payload for a 10-digit NPI."""
    clean = normalize_npi(npi)
    if not clean:
        return {
            "verified": False,
            "npi": npi,
            "error": "NPI must be exactly 10 digits.",
        }

    try:
        response = requests.get(
            NPPES_URL,
            params={"version": "2.1", "number": clean},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        return {
            "verified": False,
            "npi": clean,
            "error": f"NPPES registry unavailable ({exc.__class__.__name__}).",
        }

    results = payload.get("results") or []
    if not results:
        return {
            "verified": False,
            "npi": clean,
            "error": "No matching provider found in NPPES.",
        }

    row = results[0]
    basic = row.get("basic") or {}
    enumeration_type = row.get("enumeration_type")
    if enumeration_type == "NPI-2":
        name = basic.get("organization_name") or "Organization"
        credential = None
    else:
        parts = [
            basic.get("name_prefix"),
            basic.get("first_name"),
            basic.get("middle_name"),
            basic.get("last_name"),
            basic.get("name_suffix"),
        ]
        name = " ".join(p for p in parts if p) or "Provider"
        credential = basic.get("credential")

    taxonomies = row.get("taxonomies") or []
    primary = next((t for t in taxonomies if t.get("primary")), taxonomies[0] if taxonomies else {})
    addresses = row.get("addresses") or []
    location = next((a for a in addresses if a.get("address_purpose") == "LOCATION"), addresses[0] if addresses else {})

    return {
        "verified": True,
        "npi": clean,
        "enumeration_type": enumeration_type,
        "name": name,
        "credential": credential,
        "status": basic.get("status"),
        "taxonomy": primary.get("desc"),
        "city": location.get("city"),
        "state": location.get("state"),
        "error": None,
    }
