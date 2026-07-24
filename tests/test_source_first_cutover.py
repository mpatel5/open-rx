"""Source-first cutover gate — production snapshot must not depend on legacy catalogs."""

from __future__ import annotations

import pytest

from backend.services.knowledge.provenance_policy import (
    PROVENANCE_LEGACY_MIGRATED,
    PROVENANCE_MANUAL_TEST,
    PROVENANCE_SOURCE_EXTRACTED,
    is_production_eligible_criterion,
)
from backend.services.knowledge.snapshot import (
    activate_knowledge_snapshot,
    deactivate_knowledge_snapshot,
)


def test_transitional_snapshot_is_not_production_eligible():
    snapshot = activate_knowledge_snapshot("snap_2026_07_clinical_v1")
    assert snapshot is not None
    try:
        manifest = snapshot.manifest or {}
        assert manifest.get("production_eligible") is False
        assert manifest.get("snapshot_kind") == "transitional_migration"
        eligible = [item for item in snapshot.criteria if is_production_eligible_criterion(item)]
        assert eligible == []
        classifications = {item.get("provenanceClassification") for item in snapshot.criteria}
        assert PROVENANCE_SOURCE_EXTRACTED not in classifications
        assert PROVENANCE_LEGACY_MIGRATED in classifications or PROVENANCE_MANUAL_TEST in classifications
    finally:
        deactivate_knowledge_snapshot()


@pytest.mark.xfail(
    reason="Source-first ingestion pipelines (DailyMed/guideline/MedlinePlus) not yet implemented",
    strict=True,
)
def test_production_snapshot_builds_without_legacy_catalogs():
    """
    Final cutover gate:

    Rebuild the active clinical knowledge snapshot using only DailyMed, approved
    clinical guideline, and MedlinePlus source documents. Do not read any legacy
    clinical JSON catalog. Findings must come entirely from source_extracted criteria.
    """
    raise NotImplementedError(
        "Implement source-first snapshot builder before enabling this test."
    )
