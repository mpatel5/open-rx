"""Acquisition method types for the Evidence Acquisition Engine.

Methods map to connector priority tiers 1–6. Prefer the lowest tier that
yields an authorized channel for the source.
"""

from __future__ import annotations

from enum import Enum


class AcquisitionMethod(str, Enum):
    """Authorized acquisition channels (never means “bypass access controls”)."""

    API = "api"  # Tier 1 — official API
    BULK = "bulk"  # Tier 2 — official bulk download
    PMC = "pmc"  # Tier 3 — PubMed Central XML
    PDF = "pdf"  # Tier 4 — official PDF / published document
    LICENSED = "licensed"  # Tier 5 — licensed / commercial API
    MANUAL_UPLOAD = "manual_upload"  # Tier 6 — operator drop under data/evidence/uploads/

    # Portal-registry hints only (not executable connectors by themselves)
    PORTAL_REGISTRY = "portal_registry"  # discovery metadata; choose a real method later
    TBD = "tbd"  # channel not yet decided


# Canonical method → tier (portal_registry / tbd are not executable tiers)
METHOD_TIER: dict[AcquisitionMethod, int | None] = {
    AcquisitionMethod.API: 1,
    AcquisitionMethod.BULK: 2,
    AcquisitionMethod.PMC: 3,
    AcquisitionMethod.PDF: 4,
    AcquisitionMethod.LICENSED: 5,
    AcquisitionMethod.MANUAL_UPLOAD: 6,
    AcquisitionMethod.PORTAL_REGISTRY: None,
    AcquisitionMethod.TBD: None,
}

# source_connectors.json method strings → AcquisitionMethod
CONNECTOR_METHOD_ALIASES: dict[str, AcquisitionMethod] = {
    "official_api": AcquisitionMethod.API,
    "api": AcquisitionMethod.API,
    "bulk_xml": AcquisitionMethod.BULK,
    "bulk": AcquisitionMethod.BULK,
    "pmc_xml": AcquisitionMethod.PMC,
    "pmc": AcquisitionMethod.PMC,
    "official_pdf": AcquisitionMethod.PDF,
    "pdf": AcquisitionMethod.PDF,
    "licensed_api": AcquisitionMethod.LICENSED,
    "licensed": AcquisitionMethod.LICENSED,
    "manual_upload": AcquisitionMethod.MANUAL_UPLOAD,
    "portal_registry": AcquisitionMethod.PORTAL_REGISTRY,
    "tbd": AcquisitionMethod.TBD,
}


def parse_acquisition_method(value: str | AcquisitionMethod) -> AcquisitionMethod:
    """Parse a registry method string into ``AcquisitionMethod``."""
    if isinstance(value, AcquisitionMethod):
        return value
    key = str(value).strip().lower()
    if key in CONNECTOR_METHOD_ALIASES:
        return CONNECTOR_METHOD_ALIASES[key]
    return AcquisitionMethod(key)


def list_acquisition_methods(*, executable_only: bool = False) -> list[AcquisitionMethod]:
    """Return acquisition methods in tier order (hints last unless filtered)."""
    methods = [
        AcquisitionMethod.API,
        AcquisitionMethod.BULK,
        AcquisitionMethod.PMC,
        AcquisitionMethod.PDF,
        AcquisitionMethod.LICENSED,
        AcquisitionMethod.MANUAL_UPLOAD,
    ]
    if not executable_only:
        methods.extend([AcquisitionMethod.PORTAL_REGISTRY, AcquisitionMethod.TBD])
    return methods
