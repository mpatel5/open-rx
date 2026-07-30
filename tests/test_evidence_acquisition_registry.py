"""Evidence Acquisition registry smoke tests — no scraping."""

from backend.services.evidence.acquisition import (
    AcquisitionMethod,
    AcquisitionTier,
    BaseConnector,
    get_source,
    list_acquisition_methods,
    list_society_portals,
    list_sources,
    load_society_portals,
    load_source_connectors,
    parse_acquisition_method,
    preferred_method_for_portal,
)
from backend.services.evidence.acquisition.tiers import METHOD_BY_TIER, parse_tier


def test_registry_loads():
    doc = load_source_connectors()
    assert doc["version"] == 1
    assert isinstance(doc["sources"], list)
    assert len(doc["sources"]) >= 10


def test_dailymed_present_and_active():
    api = get_source("dailymed_api")
    bulk = get_source("dailymed_bulk_spl")
    assert api is not None
    assert bulk is not None
    assert api["acquisition_tier"] == AcquisitionTier.OFFICIAL_API
    assert bulk["acquisition_tier"] == AcquisitionTier.OFFICIAL_BULK
    assert api["status"] == "active"
    assert bulk["status"] == "active"
    assert api["rag_partition"] == "medication_safety/dailymed"


def test_tier_enum_valid():
    assert list(AcquisitionTier) == [
        AcquisitionTier.OFFICIAL_API,
        AcquisitionTier.OFFICIAL_BULK,
        AcquisitionTier.PMC_XML,
        AcquisitionTier.OFFICIAL_PDF,
        AcquisitionTier.LICENSED_API,
        AcquisitionTier.MANUAL_UPLOAD,
    ]
    for tier in AcquisitionTier:
        assert parse_tier(int(tier)) is tier
        assert tier in METHOD_BY_TIER


def test_acquisition_methods_enum_and_list():
    methods = list_acquisition_methods()
    assert AcquisitionMethod.API in methods
    assert AcquisitionMethod.BULK in methods
    assert AcquisitionMethod.PMC in methods
    assert AcquisitionMethod.PDF in methods
    assert AcquisitionMethod.LICENSED in methods
    assert AcquisitionMethod.MANUAL_UPLOAD in methods
    assert AcquisitionMethod.PORTAL_REGISTRY in methods
    assert AcquisitionMethod.TBD in methods
    assert list_acquisition_methods(executable_only=True) == [
        AcquisitionMethod.API,
        AcquisitionMethod.BULK,
        AcquisitionMethod.PMC,
        AcquisitionMethod.PDF,
        AcquisitionMethod.LICENSED,
        AcquisitionMethod.MANUAL_UPLOAD,
    ]
    assert parse_acquisition_method("official_api") is AcquisitionMethod.API
    assert parse_acquisition_method("bulk_xml") is AcquisitionMethod.BULK
    assert parse_acquisition_method("pdf") is AcquisitionMethod.PDF


def test_society_portals_mapped_as_tier4_or_licensed():
    portals = [
        s for s in list_sources() if str(s.get("id", "")).startswith("society_portal_")
    ]
    assert len(portals) >= 40
    for source in portals:
        tier = int(source["acquisition_tier"])
        assert tier in (4, 5)
        assert source.get("portal_registry_ref")


def test_portal_registry_acquisition_hints():
    catalog = load_society_portals()
    assert catalog.get("version") == 1
    portals = list_society_portals()
    assert len(portals) == 47
    for portal in portals:
        assert portal.get("acquisition_tier") in {1, 2, 3, 4, 5, 6}
        method = parse_acquisition_method(portal["acquisition_method"])
        assert method in AcquisitionMethod
    assert preferred_method_for_portal("cpic") is AcquisitionMethod.API
    assert preferred_method_for_portal("nccn") is AcquisitionMethod.LICENSED
    assert preferred_method_for_portal("acc") is AcquisitionMethod.PDF


def test_base_connector_is_stub_not_scraper():
    connector = BaseConnector("example", AcquisitionMethod.PDF)
    try:
        connector.acquire()
        assert False, "expected NotImplementedError"
    except NotImplementedError as exc:
        assert "not implemented" in str(exc).lower()
        assert "scrape" in str(exc).lower()
