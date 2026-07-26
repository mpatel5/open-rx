"""Tests for Knowledge Management dashboard service (Phase 3.3)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.knowledge.management import (
    build_knowledge_dashboard,
    get_migration_registry_summary,
    list_snapshot_history,
)


def test_list_snapshot_history_includes_clinical_snapshot():
    rows = list_snapshot_history()
    ids = {row["snapshot_id"] for row in rows}
    assert "snap_2026_07_clinical_v1" in ids


def test_migration_registry_summary_validates():
    summary = get_migration_registry_summary()
    assert summary["rule_count"] == 15
    assert summary["by_status"]["catalog_retired"] == 15


def test_build_knowledge_dashboard_shape():
    dashboard = build_knowledge_dashboard()
    assert "active_snapshot" in dashboard
    assert "migration_registry" in dashboard
    assert "feature_flags" in dashboard
    assert isinstance(dashboard["snapshots"], list)


@pytest.mark.parametrize(
    "route",
    [
        "/api/knowledge/dashboard",
        "/api/knowledge/snapshots",
        "/api/knowledge/registry",
        "/api/knowledge/feature-flags",
    ],
)
def test_knowledge_api_requires_auth(route):
    import os
    import tempfile

    from fastapi.testclient import TestClient

    auth_db = os.path.join(tempfile.gettempdir(), "openrx_test_km_api_auth.db")
    os.environ["OPENRX_PLATFORM_AUTH_DB"] = auth_db
    os.environ["OPENRX_AUTH_DEV_MODE"] = "1"

    from backend.api import app
    from backend.services.identity.platform_auth import init_platform_auth_db

    if os.path.exists(auth_db):
        os.remove(auth_db)
    init_platform_auth_db()

    client = TestClient(app)
    response = client.get(route)
    assert response.status_code == 401
