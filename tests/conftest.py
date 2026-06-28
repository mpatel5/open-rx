import os
import tempfile

import pytest

from backend.pipeline.cache import begin_request_evidence, reset_request_evidence

_REF_DB = os.path.join(tempfile.gettempdir(), "openrx_test_references.db")
os.environ.setdefault("OPENRX_REFERENCES_DB", _REF_DB)


@pytest.fixture(scope="session", autouse=True)
def _seed_reference_catalogs():
    from backend.reference_db import seed_reference_db

    seed_reference_db(force=True)


@pytest.fixture(autouse=True)
def _request_evidence_scope():
    begin_request_evidence()
    yield
    reset_request_evidence()
