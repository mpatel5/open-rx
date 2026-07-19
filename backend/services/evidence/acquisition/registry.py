"""Load evidence acquisition registries (connectors + society portals).

Control-plane metadata only — not clinical evidence, not scrape targets.

Registries::

    data/reference/evidence_acquisition/source_connectors.json
    data/reference/guideline_routes/guideline_society_portals.json
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.services.evidence.acquisition.tiers import AcquisitionTier, parse_tier
from backend.services.evidence.acquisition.types import (
    AcquisitionMethod,
    parse_acquisition_method,
)

_REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_REGISTRY_PATH = (
    _REPO_ROOT / "data" / "reference" / "evidence_acquisition" / "source_connectors.json"
)
DEFAULT_PORTALS_PATH = (
    _REPO_ROOT
    / "data"
    / "reference"
    / "guideline_routes"
    / "guideline_society_portals.json"
)


@lru_cache(maxsize=1)
def load_source_connectors(path: str | None = None) -> dict[str, Any]:
    """Load and return the full connector registry document."""
    registry_path = Path(path) if path else DEFAULT_REGISTRY_PATH
    with registry_path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or "sources" not in data:
        raise ValueError(f"Invalid source connectors registry: {registry_path}")
    for source in data["sources"]:
        parse_tier(source["acquisition_tier"])
        if source.get("method"):
            parse_acquisition_method(source["method"])
    return data


@lru_cache(maxsize=1)
def load_society_portals(path: str | None = None) -> dict[str, Any]:
    """Load society portal registry (discovery / connector config metadata)."""
    portals_path = Path(path) if path else DEFAULT_PORTALS_PATH
    with portals_path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or "domains" not in data:
        raise ValueError(f"Invalid society portals registry: {portals_path}")
    return data


def list_society_portals(*, path: str | None = None) -> list[dict[str, Any]]:
    """Flatten portal societies with specialty, evidence_domain, and acquisition hints."""
    catalog = load_society_portals(path)
    rows: list[dict[str, Any]] = []
    for domain in catalog.get("domains") or []:
        if not isinstance(domain, dict):
            continue
        specialty = domain.get("specialty")
        evidence_domain = domain.get("evidence_domain")
        for society in domain.get("societies") or []:
            if not isinstance(society, dict) or not society.get("id"):
                continue
            row = {
                **society,
                "specialty": specialty,
                "evidence_domain": society.get("evidence_domain") or evidence_domain,
            }
            method = row.get("acquisition_method")
            if method:
                row["acquisition_method_parsed"] = parse_acquisition_method(method)
            rows.append(row)
    return rows


def list_sources(
    *,
    status: str | None = None,
    tier: int | AcquisitionTier | None = None,
    path: str | None = None,
) -> list[dict[str, Any]]:
    """Return connector entries, optionally filtered by status and/or tier."""
    sources = list(load_source_connectors(path)["sources"])
    if status is not None:
        sources = [s for s in sources if s.get("status") == status]
    if tier is not None:
        want = int(parse_tier(tier))
        sources = [s for s in sources if int(s.get("acquisition_tier", -1)) == want]
    return sources


def get_source(source_id: str, *, path: str | None = None) -> dict[str, Any] | None:
    """Return one connector by ``id``, or ``None`` if missing."""
    for source in load_source_connectors(path)["sources"]:
        if source.get("id") == source_id:
            return source
    return None


def preferred_method_for_portal(society_id: str) -> AcquisitionMethod | None:
    """Return the portal registry's preferred ``acquisition_method`` hint, if any."""
    for portal in list_society_portals():
        if portal.get("id") == society_id:
            method = portal.get("acquisition_method")
            return parse_acquisition_method(method) if method else None
    return None
