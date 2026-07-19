"""Smoke tests for the society guideline portal registry."""

from backend.reference_db import (
    iter_guideline_society_portals,
    load_guideline_society_portals_catalog,
)
from backend.services.evidence.guidelines_crawler import (
    all_sources,
    society_portal_sources,
)

EXPECTED_SOCIETY_COUNT = 47
EXPECTED_SPECIALTIES = 25


def test_guideline_society_portals_registry_loads():
    catalog = load_guideline_society_portals_catalog()
    assert catalog.get("version") == 1
    domains = catalog.get("domains") or []
    assert len(domains) == EXPECTED_SPECIALTIES

    portals = iter_guideline_society_portals()
    assert len(portals) == EXPECTED_SOCIETY_COUNT
    assert all(p.get("portal_url", "").startswith("http") for p in portals)
    assert all(p.get("id") for p in portals)
    assert len({p["id"] for p in portals}) == EXPECTED_SOCIETY_COUNT

    by_id = {p["id"]: p for p in portals}
    assert by_id["acc"]["portal_url"] == "https://www.acc.org/guidelines"
    assert by_id["cpic"]["evidence_domain"] == "Pharmacogenomics"
    assert by_id["dpwg"]["evidence_domain"] == "Pharmacogenomics"
    assert by_id["ags_beers"]["evidence_domain"] == "Medication Safety"
    assert by_id["stopp_start"]["evidence_domain"] == "Medication Safety"
    assert by_id["ada"]["evidence_domain"] == "Guideline Optimization"
    assert by_id["cpic"]["acquisition_method"] == "api"
    assert by_id["nccn"]["acquisition_method"] == "licensed"
    assert by_id["acc"]["acquisition_method"] == "pdf"
    assert all(p.get("acquisition_tier") for p in portals)
    assert all(p.get("acquisition_method") for p in portals)


def test_society_portal_sources_are_opt_in_discovery_seeds():
    sources = society_portal_sources()
    assert len(sources) == EXPECTED_SOCIETY_COUNT
    assert all(s.get("seed_kind") == "society_portal" for s in sources)
    assert all(s["guideline_id"].startswith("portal_") for s in sources)

    default = all_sources(include_mothertobaby=False, include_dailymed=False)
    with_portals = all_sources(
        include_mothertobaby=False,
        include_dailymed=False,
        include_society_portals=True,
    )
    assert len(with_portals) == len(default) + EXPECTED_SOCIETY_COUNT
    assert not any(s.get("seed_kind") == "society_portal" for s in default)
