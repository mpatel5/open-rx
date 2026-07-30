"""Acquisition priority tiers (authorized methods first).

Tier 1 is preferred when available. Higher tiers are fallbacks when
lower-tier authorized channels do not exist for a source.
"""

from __future__ import annotations

from enum import IntEnum


class AcquisitionTier(IntEnum):
    """Connector priority tiers 1–6."""

    OFFICIAL_API = 1
    OFFICIAL_BULK = 2
    PMC_XML = 3
    OFFICIAL_PDF = 4
    LICENSED_API = 5
    MANUAL_UPLOAD = 6


METHOD_BY_TIER: dict[AcquisitionTier, str] = {
    AcquisitionTier.OFFICIAL_API: "official_api",
    AcquisitionTier.OFFICIAL_BULK: "bulk_xml",
    AcquisitionTier.PMC_XML: "pmc_xml",
    AcquisitionTier.OFFICIAL_PDF: "official_pdf",
    AcquisitionTier.LICENSED_API: "licensed_api",
    AcquisitionTier.MANUAL_UPLOAD: "manual_upload",
}

TIER_LABELS: dict[AcquisitionTier, str] = {
    AcquisitionTier.OFFICIAL_API: "Official API",
    AcquisitionTier.OFFICIAL_BULK: "Official bulk downloads",
    AcquisitionTier.PMC_XML: "PubMed Central XML",
    AcquisitionTier.OFFICIAL_PDF: "Official PDF / portal document",
    AcquisitionTier.LICENSED_API: "Licensed APIs",
    AcquisitionTier.MANUAL_UPLOAD: "Manual upload",
}


def parse_tier(value: int | AcquisitionTier) -> AcquisitionTier:
    """Validate and coerce a tier integer to ``AcquisitionTier``."""
    return AcquisitionTier(int(value))
