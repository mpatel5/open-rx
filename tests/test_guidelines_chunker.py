"""Tests for guideline text chunking."""

from __future__ import annotations

from backend.services.evidence.guidelines_chunker import chunk_text


def test_chunk_text_advances_with_long_tokens():
    text = " ".join(["supercalifragilisticexpialidocious"] * 200)
    chunks = chunk_text(text, chunk_size=500, chunk_overlap=50)
    assert chunks
    assert len(chunks) < 200
