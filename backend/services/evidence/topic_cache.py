"""Explicit cache outcomes for MedlinePlus topic enrichment."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.db_cache import (
    get_cached_entry,
    set_cached,
    ttl_seconds_for_source,
    is_fresh,
)

CACHE_OUTCOME_SUCCESS_WITH_CONTENT = "success_with_content"
CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT = "success_no_relevant_content"
CACHE_OUTCOME_TEMPORARY_FETCH_FAILURE = "temporary_fetch_failure"
CACHE_OUTCOME_PERMANENT_FETCH_FAILURE = "permanent_fetch_failure"
CACHE_OUTCOME_NOT_FOUND = "not_found"

CACHE_OUTCOMES = frozenset({
    CACHE_OUTCOME_SUCCESS_WITH_CONTENT,
    CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT,
    CACHE_OUTCOME_TEMPORARY_FETCH_FAILURE,
    CACHE_OUTCOME_PERMANENT_FETCH_FAILURE,
    CACHE_OUTCOME_NOT_FOUND,
})

# Temporary failures retry quickly; negative content outcomes use normal source TTL.
OUTCOME_TTL_SECONDS: dict[str, int | None] = {
    CACHE_OUTCOME_SUCCESS_WITH_CONTENT: None,
    CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT: None,
    CACHE_OUTCOME_TEMPORARY_FETCH_FAILURE: 15 * 60,
    CACHE_OUTCOME_PERMANENT_FETCH_FAILURE: 24 * 3600,
    CACHE_OUTCOME_NOT_FOUND: 24 * 3600,
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _legacy_cache_status(payload: dict[str, Any]) -> str:
    """Map pre-outcome cache rows to an explicit status."""
    if str(payload.get("cache_status") or "").strip() in CACHE_OUTCOMES:
        return str(payload["cache_status"]).strip()
    if _payload_has_topic_text(payload):
        return CACHE_OUTCOME_SUCCESS_WITH_CONTENT
    return CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT


def _payload_has_topic_text(payload: dict[str, Any]) -> bool:
    return bool(
        str(payload.get("topic_excerpt") or payload.get("topic_summary") or "").strip()
    )


def outcome_ttl_seconds(outcome: str, *, source: str) -> int:
    configured = OUTCOME_TTL_SECONDS.get(outcome)
    if configured is not None:
        return configured
    return ttl_seconds_for_source(source)


def read_topic_cache(cache_key: str, *, source: str) -> dict[str, Any] | None:
    """
    Return a cached topic payload when still fresh for its outcome.

  Only ``success_with_content`` should be treated as a content hit by callers.
    """
    entry = get_cached_entry(cache_key, source=source)
    if entry is None:
        return None

    payload, updated_at = entry
    if not isinstance(payload, dict):
        return None

    outcome = _legacy_cache_status(payload)
    ttl = outcome_ttl_seconds(outcome, source=source)
    if not is_fresh(updated_at, ttl):
        return None

    normalized = dict(payload)
    normalized["cache_status"] = outcome
    if not normalized.get("retrieved_at"):
        normalized["retrieved_at"] = updated_at
    return normalized


def write_topic_cache(
    cache_key: str,
    *,
    source: str,
    outcome: str,
    source_url: str | None = None,
    topic_summary: str = "",
    topic_excerpt: str = "",
) -> dict[str, Any]:
    payload = {
        "cache_status": outcome,
        "retrieved_at": utc_now_iso(),
        "source_url": source_url,
        "topic_summary": str(topic_summary or "").strip(),
        "topic_excerpt": str(topic_excerpt or "").strip(),
    }
    set_cached(cache_key, source, payload)
    return payload


def is_content_cache_hit(cached: dict[str, Any] | None) -> bool:
    return (
        isinstance(cached, dict)
        and cached.get("cache_status") == CACHE_OUTCOME_SUCCESS_WITH_CONTENT
        and _payload_has_topic_text(cached)
    )


def is_negative_cache_hit(cached: dict[str, Any] | None) -> bool:
    if not isinstance(cached, dict):
        return False
    outcome = str(cached.get("cache_status") or "").strip()
    return outcome in {
        CACHE_OUTCOME_SUCCESS_NO_RELEVANT_CONTENT,
        CACHE_OUTCOME_PERMANENT_FETCH_FAILURE,
        CACHE_OUTCOME_NOT_FOUND,
    }


def should_retry_fetch(cached: dict[str, Any] | None) -> bool:
    """True when a prior temporary failure has expired or no cache exists."""
    if cached is None:
        return True
    return str(cached.get("cache_status") or "").strip() == CACHE_OUTCOME_TEMPORARY_FETCH_FAILURE
