"""Quick unit checks for TTL-aware cache behavior."""

from datetime import datetime, timedelta, timezone

from backend.db_cache import get_cached, has_fresh_cache, init_cache, is_fresh, set_cached, ttl_seconds_for_source


def test_freshness_and_miss():
    init_cache()

    set_cached("test:ttl:hit", "rxnorm", {"value": 1})
    assert get_cached("test:ttl:hit", source="rxnorm") == {"value": 1}

    stale_time = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
    set_cached("test:ttl:stale", "rxnorm", {"value": 2})

    import sqlite3
    from backend.db_cache import db_path_for_source

    conn = sqlite3.connect(db_path_for_source("rxnorm"))
    cur = conn.cursor()
    cur.execute(
        "UPDATE api_cache SET updated_at = ? WHERE cache_key = ?",
        (stale_time, "test:ttl:stale"),
    )
    conn.commit()
    conn.close()

    assert get_cached("test:ttl:stale", source="rxnorm") is None
    assert get_cached("test:ttl:missing", source="rxnorm") is None
    assert is_fresh(stale_time, ttl_seconds_for_source("rxnorm")) is False


def test_has_fresh_cache_without_json_parse():
    init_cache()
    set_cached("test:has_fresh:hit", "rxnorm", {"value": 1})
    assert has_fresh_cache("test:has_fresh:hit", "rxnorm") is True
    assert has_fresh_cache("test:has_fresh:missing", "rxnorm") is False


if __name__ == "__main__":
    test_freshness_and_miss()
    print("db_cache TTL checks passed.")
