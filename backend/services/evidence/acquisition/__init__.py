"""Evidence Acquisition Engine.

Peer foundational service to Evidence Retrieval. Role:

  Acquire authorized documents (APIs, bulk downloads, PMC, licensed sources,
  official PDFs, manual uploads) → normalize → version → chunk → embed →
  index into partitioned stores under ``data/evidence/``.

Executable paths today:

  - Tier 4: ``official_pdf`` (curated direct PDF URLs only)
  - Tier 6: ``manual_upload`` (``data/evidence/uploads/``)

This package intentionally contains **no HTML scraping** and never bypasses
403s / paywalls. See ``docs/evidence_acquisition.md``.
"""

from backend.services.evidence.acquisition.connector import (
    AcquisitionResult,
    BaseConnector,
    Connector,
)
from backend.services.evidence.acquisition.registry import (
    get_source,
    list_society_portals,
    list_sources,
    load_society_portals,
    load_source_connectors,
    preferred_method_for_portal,
)
from backend.services.evidence.acquisition.tiers import (
    AcquisitionTier,
    METHOD_BY_TIER,
)
from backend.services.evidence.acquisition.types import (
    AcquisitionMethod,
    list_acquisition_methods,
    parse_acquisition_method,
)

__all__ = [
    "AcquisitionMethod",
    "AcquisitionResult",
    "AcquisitionTier",
    "BaseConnector",
    "Connector",
    "METHOD_BY_TIER",
    "get_source",
    "list_acquisition_methods",
    "list_society_portals",
    "list_sources",
    "load_society_portals",
    "load_source_connectors",
    "parse_acquisition_method",
    "preferred_method_for_portal",
]
