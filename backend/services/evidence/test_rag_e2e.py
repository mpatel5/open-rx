"""Guideline RAG e2e — requires a built guidelines index.

Prefer tests/test_guideline_rag_e2e.py. This module is kept for discoverability
next to the evidence package but skips when the index is empty.
"""

from __future__ import annotations

import pytest


def _index_ready() -> bool:
    try:
        from backend.services.evidence.guidelines_db import init_guidelines_db
        import sqlite3
        from backend.paths import resolve_db_path

        init_guidelines_db()
        path = resolve_db_path("OPENRX_GUIDELINES_DB", "openrx_guidelines.db")
        conn = sqlite3.connect(path)
        try:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%chunk%'"
            ).fetchone()
            if not row:
                return False
            table = row[0]
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            return count > 0
        finally:
            conn.close()
    except Exception:
        return False


@pytest.mark.skipif(not _index_ready(), reason="Guidelines index empty — run build_guideline_index.py")
def test_rag_e2e_retrieves_chunks():
    from backend.services.optimization.guidelines import check_guideline_adherence

    meds = [
        {"raw_name": "lisinopril 10mg", "generic_name": "lisinopril",
         "status": "found", "related": {"IN": ["lisinopril"]}},
        {"raw_name": "metformin 500mg", "generic_name": "metformin",
         "status": "found", "related": {"IN": ["metformin"]}},
    ]
    patient = {"conditions": ["Heart Failure", "Type 2 Diabetes"], "age": 65}
    result = check_guideline_adherence(meds, patient)
    evidence = result.get("guideline_evidence") or []
    assert len(evidence) > 0
