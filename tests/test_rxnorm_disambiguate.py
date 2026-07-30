"""Tests for RxNorm medication disambiguation (patient confirm flow)."""

from unittest.mock import patch

from backend.services.normalization.rxnorm import disambiguate_medication


def test_disambiguate_flaggyl_prefers_flagyl():
    approx = {
        "approximateGroup": {
            "candidate": [
                {"rxcui": "202866", "score": "8.3", "name": "Flagyl", "rank": "1"},
                {"rxcui": "1169008", "score": "8.2", "name": "Flagyl Pill", "rank": "2"},
            ]
        }
    }

    class _Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return approx

    def fake_props(rxcui):
        return {
            "202866": {"name": "Flagyl", "tty": "BN"},
            "1169008": {"name": "Flagyl Pill", "tty": "SBD"},
        }.get(rxcui, {"name": None, "tty": None})

    with patch("backend.services.normalization.rxnorm.get_cached", return_value=None), \
         patch("backend.services.normalization.rxnorm.set_cached"), \
         patch("backend.services.normalization.rxnorm.wait_for_rxnorm_slot"), \
         patch("backend.services.normalization.rxnorm._get_properties", side_effect=fake_props), \
         patch("backend.services.normalization.rxnorm.requests.get", return_value=_Resp()):
        result = disambiguate_medication("Flaggyl")

    assert result["query"] == "Flaggyl"
    assert result["tier"] in {"needs_confirmation", "disambiguation"}
    assert result["candidates"][0]["normalized_name"] == "Flagyl"
    assert result["candidates"][0]["rxcui"] == "202866"


def test_disambiguate_mehotrate_uses_local_fuzzy_fallback():
    """Hard typo RxNorm approximateTerm misses — local fuzzy should still surface methotrexate."""

    class _EmptyApprox:
        def raise_for_status(self):
            return None

        def json(self):
            return {"approximateGroup": {}}

    class _EmptySpell:
        def raise_for_status(self):
            return None

        def json(self):
            return {"suggestionGroup": {"suggestionList": {}}}

    def fake_get(url, params=None, timeout=10):
        if "spellingsuggestions" in url:
            return _EmptySpell()
        return _EmptyApprox()

    with patch("backend.services.normalization.rxnorm.get_cached", return_value=None), \
         patch("backend.services.normalization.rxnorm.set_cached"), \
         patch("backend.services.normalization.rxnorm.wait_for_rxnorm_slot"), \
         patch(
             "backend.services.normalization.rxnorm.lookup_drug_name",
             return_value={
                 "status": "found",
                 "rxcui": "6851",
                 "generic_name": "methotrexate",
                 "term_type": "IN",
             },
         ), \
         patch(
             "backend.services.normalization.rxnorm._get_properties",
             return_value={"name": "methotrexate", "tty": "IN"},
         ), \
         patch("backend.services.normalization.rxnorm.requests.get", side_effect=fake_get):
        result = disambiguate_medication("mehotrate")

    assert result["candidates"]
    assert result["candidates"][0]["normalized_name"].lower() == "methotrexate"


def test_disambiguate_empty_query():
    result = disambiguate_medication("   ")
    assert result["tier"] == "unresolved"
    assert result["candidates"] == []
