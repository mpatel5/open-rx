"""Tests for resolve_to_ingredient on the production RxNorm normalizer.

All HTTP, SQLite caching, and rate limiting are mocked — no live RxNav calls.
The key behavioral guarantee: brand names ("Coumadin"), ingredient names
("warfarin"), and clinical-drug strings ("warfarin 5 mg tablet") all collapse
to the SAME ingredient RxCUI, because constraint stores key on ingredients
(TTY=IN) and any mismatch means findings silently never fire.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
import requests

from backend.services.normalization import rxnorm

WARFARIN_IN = "11289"    # ingredient RxCUI for warfarin
COUMADIN_BN = "202421"   # brand concept
WARFARIN_SCD = "855333"  # warfarin 5 mg oral tablet (clinical drug)

# name → RxCUI list returned by /rxcui.json
_NAME_TO_RXCUIS = {
    "coumadin": [COUMADIN_BN],
    "warfarin": [WARFARIN_IN],
    "warfarin 5 mg tablet": [WARFARIN_SCD],
}

# rxcui → properties returned by /rxcui/{id}/properties.json
_PROPERTIES = {
    COUMADIN_BN: {"name": "Coumadin", "tty": "BN"},
    WARFARIN_IN: {"name": "warfarin", "tty": "IN"},
    WARFARIN_SCD: {"name": "warfarin 5 MG Oral Tablet", "tty": "SCD"},
}

# every warfarin-family concept relates to the same ingredient
_RXCUI_TO_INGREDIENT = {
    COUMADIN_BN: WARFARIN_IN,
    WARFARIN_IN: WARFARIN_IN,
    WARFARIN_SCD: WARFARIN_IN,
}


class _FakeResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _fake_get(url, params=None, timeout=None):
    params = params or {}
    if url.endswith("/rxcui.json"):
        name = (params.get("name") or "").lower()
        rxcuis = _NAME_TO_RXCUIS.get(name)
        return _FakeResponse({"idGroup": {"rxnormId": rxcuis or []}})
    if url.endswith("/properties.json"):
        rxcui = url.split("/rxcui/")[1].split("/")[0]
        return _FakeResponse({"properties": _PROPERTIES.get(rxcui, {})})
    if "/related.json" in url:
        rxcui = url.split("/rxcui/")[1].split("/")[0]
        ingredient = _RXCUI_TO_INGREDIENT.get(rxcui)
        if not ingredient:
            return _FakeResponse({"relatedGroup": {"conceptGroup": []}})
        return _FakeResponse({
            "relatedGroup": {
                "conceptGroup": [
                    {"tty": "IN", "conceptProperties": [
                        {"rxcui": ingredient, "name": "warfarin", "tty": "IN"},
                    ]},
                ],
            },
        })
    raise AssertionError(f"Unexpected URL in test: {url}")


@pytest.fixture(autouse=True)
def _isolated_cache_and_rate_limit(monkeypatch):
    """Replace the SQLite cache with an in-memory dict and no-op the limiter."""
    store: dict[str, object] = {}

    def fake_get_cached(cache_key, source=None, ttl_seconds=None):
        return store.get(cache_key)

    def fake_set_cached(cache_key, source, data):
        store[cache_key] = data

    monkeypatch.setattr(rxnorm, "get_cached", fake_get_cached)
    monkeypatch.setattr(rxnorm, "set_cached", fake_set_cached)
    monkeypatch.setattr(rxnorm, "wait_for_rxnorm_slot", lambda *_a, **_k: None)
    yield store


def test_brand_ingredient_and_clinical_drug_resolve_to_same_ingredient():
    """The critical guarantee: all warfarin spellings key on one RxCUI."""
    with patch.object(rxnorm.requests, "get", side_effect=_fake_get):
        results = {
            rxnorm.resolve_to_ingredient("Coumadin"),
            rxnorm.resolve_to_ingredient("warfarin"),
            rxnorm.resolve_to_ingredient("warfarin 5 mg tablet"),
        }
    assert results == {WARFARIN_IN}


def test_no_match_returns_none():
    with patch.object(rxnorm.requests, "get", side_effect=_fake_get):
        assert rxnorm.resolve_to_ingredient("notadrug xyz") is None


def test_empty_and_whitespace_names_return_none_without_network():
    with patch.object(rxnorm.requests, "get", side_effect=AssertionError("no calls expected")):
        assert rxnorm.resolve_to_ingredient("") is None
        assert rxnorm.resolve_to_ingredient("   ") is None


def test_network_failure_returns_none_not_raise():
    def _boom(url, params=None, timeout=None):
        raise requests.ConnectionError("network down")

    with patch.object(rxnorm.requests, "get", side_effect=_boom):
        assert rxnorm.resolve_to_ingredient("warfarin") is None


def test_network_failure_is_not_cached_but_success_is(_isolated_cache_and_rate_limit):
    def _boom(url, params=None, timeout=None):
        raise requests.ConnectionError("transient")

    # Transient failure: nothing cached, so a retry can succeed.
    with patch.object(rxnorm.requests, "get", side_effect=_boom):
        assert rxnorm.resolve_to_ingredient("warfarin") is None
    with patch.object(rxnorm.requests, "get", side_effect=_fake_get):
        assert rxnorm.resolve_to_ingredient("warfarin") == WARFARIN_IN

    # Success is cached end-to-end: further lookups make no HTTP calls.
    with patch.object(rxnorm.requests, "get", side_effect=AssertionError("cache miss")):
        assert rxnorm.resolve_to_ingredient("warfarin") == WARFARIN_IN


def test_definitive_no_match_is_cached():
    calls = {"n": 0}

    def _counting_get(url, params=None, timeout=None):
        calls["n"] += 1
        return _fake_get(url, params=params, timeout=timeout)

    with patch.object(rxnorm.requests, "get", side_effect=_counting_get):
        assert rxnorm.resolve_to_ingredient("notadrug xyz") is None
        first = calls["n"]
        assert rxnorm.resolve_to_ingredient("notadrug xyz") is None
    assert calls["n"] == first  # second lookup served entirely from cache


def test_combination_product_returns_all_ingredient_rxcuis():
    """lisinopril/HCTZ-style combos must expose every ingredient RxCUI."""
    combo_related = {
        "relatedGroup": {
            "conceptGroup": [
                {"tty": "IN", "conceptProperties": [
                    {"rxcui": "29046", "name": "lisinopril", "tty": "IN"},
                    {"rxcui": "5487", "name": "hydrochlorothiazide", "tty": "IN"},
                ]},
            ],
        },
    }

    def _get(url, params=None, timeout=None):
        assert "/related.json" in url
        return _FakeResponse(combo_related)

    with patch.object(rxnorm.requests, "get", side_effect=_get):
        assert rxnorm._get_ingredient_rxcuis("308135") == ["29046", "5487"]
        # first-ingredient convenience wrapper
        assert rxnorm._get_ingredient_rxcui("308135") == "29046"


def test_concept_with_no_ingredient_relation_returns_none():
    """A resolvable concept with no IN relation cannot key the store."""
    name_to_rxcuis = dict(_NAME_TO_RXCUIS)
    name_to_rxcuis["odd concept"] = ["999999"]
    properties = dict(_PROPERTIES)
    properties["999999"] = {"name": "odd concept", "tty": "BPCK"}

    def _get(url, params=None, timeout=None):
        params = params or {}
        if url.endswith("/rxcui.json"):
            name = (params.get("name") or "").lower()
            return _FakeResponse({"idGroup": {"rxnormId": name_to_rxcuis.get(name) or []}})
        if url.endswith("/properties.json"):
            rxcui = url.split("/rxcui/")[1].split("/")[0]
            return _FakeResponse({"properties": properties.get(rxcui, {})})
        if "/related.json" in url:
            return _FakeResponse({"relatedGroup": {"conceptGroup": []}})
        raise AssertionError(f"Unexpected URL: {url}")

    with patch.object(rxnorm.requests, "get", side_effect=_get):
        assert rxnorm.resolve_to_ingredient("odd concept") is None


def test_incomplete_found_cache_is_rejected():
    """Poisoned {'status': 'found'} rows must not short-circuit a real lookup."""
    poisoned = {"status": "found"}  # no rxcui / generic_name — the metformin bug
    calls = {"n": 0}

    def _cached(key, source=None, ttl_seconds=None):
        # Only poison the name-lookup keys; rxcui/property subkeys stay misses.
        if ":lookup:" in key:
            return poisoned
        return None

    def _counting_get(url, params=None, timeout=None):
        calls["n"] += 1
        return _fake_get(url, params=params, timeout=timeout)

    with patch.object(rxnorm, "get_rxnorm", return_value=poisoned), \
         patch.object(rxnorm, "get_cached", side_effect=_cached), \
         patch.object(rxnorm, "set_cached"), \
         patch.object(rxnorm, "store_rxnorm"), \
         patch.object(rxnorm, "wait_for_rxnorm_slot"), \
         patch.object(rxnorm, "_get_drug_classes", return_value=[]), \
         patch.object(rxnorm.requests, "get", side_effect=_counting_get):
        result = rxnorm.lookup_drug_name("warfarin", full_metadata=True)

    assert calls["n"] > 0
    assert result["status"] == "found"
    assert result["rxcui"] == WARFARIN_IN
    assert result["generic_name"] == "warfarin"


def test_scd_display_prefers_ingredient_name():
    """Clinical-drug concepts should surface the ingredient, not the SCD string."""
    with patch.object(rxnorm, "get_rxnorm", return_value=None), \
         patch.object(rxnorm, "get_cached", return_value=None), \
         patch.object(rxnorm, "set_cached"), \
         patch.object(rxnorm, "store_rxnorm"), \
         patch.object(rxnorm, "wait_for_rxnorm_slot"), \
         patch.object(rxnorm, "_get_drug_classes", return_value=[]), \
         patch.object(rxnorm.requests, "get", side_effect=_fake_get):
        result = rxnorm.lookup_drug_name("warfarin 5 mg tablet", full_metadata=True)

    assert result["rxcui"] == WARFARIN_SCD
    assert result["generic_name"] == "warfarin"
    assert result["term_type"] == "SCD"


def test_get_related_splits_multi_tty(monkeypatch):
    """RxNav rejects tty=SCD+SBD+DF; fetch each TTY and merge."""
    calls = []

    class _Resp:
        def raise_for_status(self):
            return None

        def json(self):
            tty = calls[-1]
            return {
                "relatedGroup": {
                    "conceptGroup": [
                        {
                            "tty": tty,
                            "conceptProperties": [
                                {"name": f"penicillin V potassium 250 MG Oral Tablet"}
                                if tty == "SCD"
                                else {"name": "Oral Tablet"}
                            ],
                        }
                    ]
                }
            }

    def fake_get(url, params=None, timeout=None):
        calls.append(params.get("tty"))
        return _Resp()

    monkeypatch.setattr(rxnorm, "get_cached", lambda *a, **k: None)
    monkeypatch.setattr(rxnorm, "set_cached", lambda *a, **k: None)
    monkeypatch.setattr(rxnorm.requests, "get", fake_get)

    related = rxnorm._get_related("203195", tty="SCD+SBD+DF")
    assert calls == ["SCD", "SBD", "DF"]
    assert related["SCD"] == ["penicillin V potassium 250 MG Oral Tablet"]
    assert related["DF"] == ["Oral Tablet"]
