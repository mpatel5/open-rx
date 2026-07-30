"""Reference DB seed and API-only catalog checks."""

from backend.reference_db import (
    API_ONLY_NOTE,
    clinical_catalog_stats,
    ensure_reference_db,
    load_cpic_rules,
    seed_reference_db,
)


def test_reference_db_seeds_cpic_catalog():
    seed_reference_db(force=True)
    stats = clinical_catalog_stats()

    assert stats["access_model"] == "api_only"
    assert stats["catalog_count"] >= 4
    assert stats.get("clinical_override_rule_count", 0) >= 1
    assert stats["document_count"] == 0
    assert stats["rule_count"] == 0
    assert stats["note"] == API_ONLY_NOTE
    assert len(load_cpic_rules()) >= 1


def test_ensure_reference_db_idempotent():
    ensure_reference_db()
    ensure_reference_db()
    assert clinical_catalog_stats()["cpic_rule_count"] >= 1
