"""Tests for governed evidence package RAG indexing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.evidence import evidence_package_rag as rag
from backend.services.evidence.guidelines_db import chunk_count, delete_chunks_for_source_urls, init_guidelines_db


@pytest.fixture
def evidence_package(tmp_path, monkeypatch):
    package = tmp_path / "data" / "evidence" / "infectious" / "idsa" / "demo_guideline_2025"
    package.mkdir(parents=True)
    (package / "extracted.txt").write_text(
        "Clinical Practice Guideline Demo\n\n"
        + ("Patients with infection should receive appropriate antimicrobial therapy. " * 40),
        encoding="utf-8",
    )
    (package / "metadata.json").write_text(
        json.dumps(
            {
                "organization_id": "idsa",
                "clinical_domain": "infectious",
                "document_slug": "demo_guideline_2025",
                "title": "IDSA Demo Guideline (2025)",
                "publication_year": 2025,
                "document_hash": "abc123",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(rag, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(rag, "EVIDENCE_ROOT", tmp_path / "data" / "evidence")
    return package


def test_package_to_rag_source(evidence_package):
    source = rag.package_to_rag_source(evidence_package)
    assert source is not None
    assert source["guideline_id"] == "idsa_demo_guideline_2025"
    assert source["url"] == "evidence://data/evidence/infectious/idsa/demo_guideline_2025"
    assert source["category"] == "Infectious Disease"
    assert "antimicrobial therapy" in source["raw_text"]


def test_index_evidence_packages_inserts_chunks(evidence_package, tmp_path, monkeypatch):
    db_path = tmp_path / "guidelines.db"
    monkeypatch.setenv("OPENRX_GUIDELINES_DB", str(db_path))
    import backend.services.evidence.guidelines_db as guidelines_db

    monkeypatch.setattr(guidelines_db, "DB_PATH", str(db_path))

    def _fake_embed(chunks):
        for chunk in chunks:
            chunk["embedding"] = __import__("numpy").zeros(384, dtype="float32")
        return chunks

    monkeypatch.setattr(rag, "embed_chunks", _fake_embed)

    before = chunk_count()
    result = rag.index_evidence_packages([evidence_package])
    after = chunk_count()

    assert result["packages_indexed"] == 1
    assert result["chunks_indexed"] > 0
    assert after > before

    # Re-index replaces prior chunks for the same source URL.
    replaced = rag.index_evidence_packages([evidence_package])
    assert replaced["packages_indexed"] == 1
    assert chunk_count() == after

    delete_chunks_for_source_urls([rag.evidence_source_url(evidence_package)])
