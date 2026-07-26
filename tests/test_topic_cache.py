"""Tests for explicit MedlinePlus topic cache outcomes."""

from __future__ import annotations

import os
import tempfile

os.environ["OPENRX_MEDLINEPLUS_CACHE_DB"] = os.path.join(
    tempfile.gettempdir(),
    "openrx_topic_cache_test.db",
)

from backend.services.evidence.topic_cache import (
    CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT,
    CACHE_OUTCOME_SUCCESS_WITH_CONTENT,
    CACHE_OUTCOME_TEMPORARY_FETCH_FAILURE,
    is_content_cache_hit,
    is_negative_cache_hit,
    read_topic_cache,
    write_topic_cache,
)


def test_only_success_with_content_is_content_hit():
    assert is_content_cache_hit({
        "cache_status": CACHE_OUTCOME_SUCCESS_WITH_CONTENT,
        "topic_excerpt": "Take the missed dose as soon as you remember.",
    })
    assert not is_content_cache_hit({
        "cache_status": CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT,
        "topic_excerpt": "",
    })
    assert not is_content_cache_hit({
        "cache_status": CACHE_OUTCOME_TEMPORARY_FETCH_FAILURE,
        "topic_excerpt": "",
    })


def test_negative_cache_hit_blocks_refetch_window():
    cached = {
        "cache_status": CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT,
        "topic_excerpt": "",
        "topic_summary": "",
    }
    assert is_negative_cache_hit(cached)
    assert not is_content_cache_hit(cached)


def test_write_and_read_success_with_content_roundtrip():
    cache_key = "medlineplus:topic:missed_dose:v3:https://example.test/drug"
    write_topic_cache(
        cache_key,
        source="MedlinePlus",
        outcome=CACHE_OUTCOME_SUCCESS_WITH_CONTENT,
        source_url="https://example.test/drug",
        topic_excerpt="Take the missed dose as soon as you remember.",
        topic_summary="Take the missed dose as soon as you remember.",
    )
    cached = read_topic_cache(cache_key, source="MedlinePlus")
    assert cached is not None
    assert cached["cache_status"] == CACHE_OUTCOME_SUCCESS_WITH_CONTENT
    assert "missed dose" in (cached.get("topic_excerpt") or "").lower()
    assert cached.get("source_url") == "https://example.test/drug"
    assert cached.get("retrieved_at")
