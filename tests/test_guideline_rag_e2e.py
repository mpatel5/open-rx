"""Convert the RAG e2e smoke script into a skippable pytest.

Requires a built guideline index (scripts/build_guideline_index.py) and
network/embedding access. Skipped automatically when the index is empty.
"""

from __future__ import annotations

import pytest

from backend.services.optimization.guidelines import check_guideline_adherence


def _index_ready() -> bool:
    try:
        from backend.services.evidence.guidelines_db import chunk_count, init_guidelines_db

        init_guidelines_db()
        return chunk_count() > 0
    except Exception:
        return False


@pytest.mark.skipif(not _index_ready(), reason="Guidelines index empty — run build_guideline_index.py")
def test_guideline_rag_retrieves_chunks():
    meds = [
        {"raw_name": "lisinopril 10mg", "generic_name": "lisinopril",
         "status": "found", "related": {"IN": ["lisinopril"]}},
        {"raw_name": "metoprolol 25mg", "generic_name": "metoprolol",
         "status": "found", "related": {"IN": ["metoprolol"]}},
        {"raw_name": "metformin 500mg", "generic_name": "metformin",
         "status": "found", "related": {"IN": ["metformin"]}},
    ]
    patient = {"conditions": ["Heart Failure", "Type 2 Diabetes"], "age": 65}
    result = check_guideline_adherence(meds, patient)
    evidence = result.get("guideline_evidence") or []
    assert len(evidence) > 0
    assert any(e.get("similarity", 0) >= 0.4 for e in evidence)
