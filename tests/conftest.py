import os
import tempfile

import pytest

from backend.pipeline.cache import begin_request_evidence, reset_request_evidence

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_references.db")
_GUIDELINES_DB = os.path.join(tempfile.gettempdir(), "openrx_test_guidelines.db")
_DOSE_RULES_DB = os.path.join(tempfile.gettempdir(), "openrx_test_dose_rules.db")
_REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
_SNAPSHOT_ROOT = os.path.join(_REPO_ROOT, "data", "knowledge_snapshots")
os.environ.setdefault("OPENRX_REFERENCES_DB", _REF_DB)
os.environ.setdefault("OPENRX_GUIDELINES_DB", _GUIDELINES_DB)
os.environ.setdefault("OPENRX_DOSE_RULES_DB", _DOSE_RULES_DB)
os.environ.setdefault("OPENRX_SKIP_PIPELINE_WARM", "1")
os.environ["OPENRX_DEV_PATIENT_EMAIL"] = "dev@openrx.local"
os.environ["OPENRX_DEV_PATIENT_PASSWORD"] = "password123"


@pytest.fixture(scope="session", autouse=True)
def _seed_reference_catalogs():
    from backend.reference_db import seed_reference_db
    from backend.services.evidence.guidelines_db import init_guidelines_db

    seed_reference_db(force=True)
    init_guidelines_db()


@pytest.fixture(autouse=True)
def _request_evidence_scope():
    begin_request_evidence()
    yield
    reset_request_evidence()


_ACTIVE_POINTER_STATE = {
    "active_snapshot_id": None,
    "active_policy_snapshot_id": "clinical_policy_v1",
}


@pytest.fixture(autouse=True)
def _neutralize_production_runtime(monkeypatch):
    """Tests default to legacy-isolated mode unless they opt into production snapshot/flags."""
    _ACTIVE_POINTER_STATE["active_snapshot_id"] = None
    _ACTIVE_POINTER_STATE["active_policy_snapshot_id"] = "clinical_policy_v1"
    monkeypatch.setenv("OPENRX_DISABLE_PRODUCTION_DEFAULTS", "1")
    for name in (
        "OPENRX_GUIDELINE_GAPS_GOVERNED_RUNTIME",
        "OPENRX_GUIDELINE_GAPS_GOVERNED_AF",
        "OPENRX_GUIDELINE_GAPS_GOVERNED_HYPERKALEMIA",
        "OPENRX_GUIDELINE_GAPS_AF_PARITY",
        "OPENRX_ACTIVE_KNOWLEDGE_SNAPSHOT",
        "OPENRX_REQUIRE_GOVERNED_KNOWLEDGE",
        "OPENRX_GOVERNED_SOURCE_EXTRACTED_ONLY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        "backend.services.knowledge.snapshot._read_active_pointer",
        lambda: _ACTIVE_POINTER_STATE,
    )
    from backend.services.knowledge.snapshot import active_knowledge_snapshot, deactivate_knowledge_snapshot
    import backend.services.knowledge.snapshot as snapshot_module

    snapshot_module._SNAPSHOT_ROOT = __import__("pathlib").Path(_SNAPSHOT_ROOT)
    active_knowledge_snapshot.cache_clear()
    yield
    _ACTIVE_POINTER_STATE["active_snapshot_id"] = None
    snapshot_module._SNAPSHOT_ROOT = __import__("pathlib").Path(_SNAPSHOT_ROOT)
    deactivate_knowledge_snapshot()
    active_knowledge_snapshot.cache_clear()
