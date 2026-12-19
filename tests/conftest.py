import copy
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

_KSR_BUILD_CACHE = None


_EVIDENCE_ROOT = os.path.join(_REPO_ROOT, "data", "evidence")


def pytest_collection_modifyitems(config, items):
    """Skip tests whose licensed guideline text is not present.

    Society guideline text (ACC/AHA, ADA, ...) is uploaded by the operator under
    license and is not committed to this public repo, so ``extracted.txt`` exists
    on a dev machine but not on CI runners. Tests that ingest it are marked
    ``@pytest.mark.requires_evidence_corpus("<partition>/<package>")``.
    """
    for item in items:
        for marker in item.iter_markers(name="requires_evidence_corpus"):
            missing = [
                path
                for path in marker.args
                if not os.path.isfile(os.path.join(_EVIDENCE_ROOT, path, "extracted.txt"))
            ]
            if missing:
                item.add_marker(
                    pytest.mark.skip(
                        reason="licensed guideline text not checked out: " + ", ".join(missing)
                    )
                )
                break


@pytest.fixture(scope="session", autouse=True)
def _seed_reference_catalogs():
    from backend.reference_db import seed_reference_db
    from backend.services.evidence.guidelines_db import init_guidelines_db

    seed_reference_db(force=True)
    init_guidelines_db()


@pytest.fixture(autouse=True)
def _cache_knowledge_registry_build(monkeypatch, tmp_path):
    """Build the knowledge-source registry once per session; hand out deep copies.

    Verification tests call ``load_registry(refresh=True)`` repeatedly. Rebuilding
    parses every local guideline PDF and dominates suite runtime. Deep copies keep
    mutating tests from poisoning the shared cache or writing the repo registry.
    """
    global _KSR_BUILD_CACHE
    from backend.services.evidence import knowledge_source_registry as ksr

    real_build = ksr.build_knowledge_source_registry
    registry_path = tmp_path / "knowledge_sources_registry.json"

    def cached_build():
        global _KSR_BUILD_CACHE
        if _KSR_BUILD_CACHE is None:
            _KSR_BUILD_CACHE = real_build()
        return copy.deepcopy(_KSR_BUILD_CACHE)

    monkeypatch.setattr(ksr, "build_knowledge_source_registry", cached_build)
    monkeypatch.setattr(ksr, "REGISTRY_PATH", registry_path)
    ksr._registry_cache = None
    yield
    ksr._registry_cache = None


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
    from backend.services.knowledge.snapshot import active_knowledge_snapshot, _load_snapshot
    import backend.services.knowledge.snapshot as snapshot_module
    from pathlib import Path as _Path

    snapshot_module._SNAPSHOT_ROOT = _Path(_SNAPSHOT_ROOT)
    active_pointer_path = _Path(_SNAPSHOT_ROOT) / "active.json"
    preserved_active_pointer = (
        active_pointer_path.read_text() if active_pointer_path.exists() else None
    )

    def _deactivate_without_writing_active_json() -> None:
        """Isolate tests without mutating repo active.json on disk."""
        _ACTIVE_POINTER_STATE["active_snapshot_id"] = None
        _ACTIVE_POINTER_STATE["active_policy_snapshot_id"] = "clinical_policy_v1"
        active_knowledge_snapshot.cache_clear()

    def _activate_without_writing_active_json(snapshot_id: str):
        """Point in-memory test pointer only — never rewrite repo active.json."""
        snapshot = _load_snapshot(snapshot_id)
        if snapshot is None:
            return None
        _ACTIVE_POINTER_STATE["active_snapshot_id"] = snapshot_id
        active_knowledge_snapshot.cache_clear()
        return snapshot

    monkeypatch.setattr(
        snapshot_module,
        "deactivate_knowledge_snapshot",
        _deactivate_without_writing_active_json,
    )
    monkeypatch.setattr(
        snapshot_module,
        "activate_knowledge_snapshot",
        _activate_without_writing_active_json,
    )
    active_knowledge_snapshot.cache_clear()
    yield
    _ACTIVE_POINTER_STATE["active_snapshot_id"] = None
    snapshot_module._SNAPSHOT_ROOT = _Path(_SNAPSHOT_ROOT)
    # Restore disk pointer if any test bypassed the in-memory patches.
    if preserved_active_pointer is not None:
        active_pointer_path.write_text(preserved_active_pointer)
    active_knowledge_snapshot.cache_clear()
