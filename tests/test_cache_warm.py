from unittest.mock import patch

from backend.data.cache_warm_list import load_cache_warm_names
from backend.db_cache import get_cached, set_cached
from backend.services.normalization.rxnorm import _prefetch_properties, prefetch_rxnorm_metadata


def test_load_cache_warm_names_includes_seed_and_allergens():
    names = load_cache_warm_names()
    lowered = {name.lower() for name in names}
    assert "metformin" in lowered
    assert "penicillin" in lowered
    assert len(names) == len(lowered)


def test_load_cache_warm_names_can_skip_allergens():
    with_allergens = {n.lower() for n in load_cache_warm_names(include_allergens=True)}
    without = {n.lower() for n in load_cache_warm_names(include_allergens=False)}
    assert "penicillin" in with_allergens
    assert "penicillin" not in without
    assert without.issubset(with_allergens)


def test_prefetch_properties_fills_cache(monkeypatch):
    calls: list[str] = []

    def fake_get_properties(rxcui: str) -> dict:
        calls.append(rxcui)
        props = {"name": f"drug-{rxcui}", "tty": "IN"}
        set_cached(f"rxnorm:properties:{rxcui}", "rxnorm", props)
        return props

    monkeypatch.setattr(
        "backend.services.normalization.rxnorm._get_properties",
        fake_get_properties,
    )
    monkeypatch.setattr(
        "backend.services.normalization.rxnorm.wait_for_rxnorm_slot",
        lambda _interval: None,
    )
    monkeypatch.setattr(
        "backend.services.normalization.rxnorm.get_cached",
        lambda _key, source="rxnorm": None,
    )

    _prefetch_properties(["101", "102", "101"])
    assert calls == ["101", "102"]
    assert get_cached("rxnorm:properties:101", source="rxnorm") is not None


def test_prefetch_rxnorm_metadata_skips_cached_related(monkeypatch):
    set_cached("rxnorm:properties:55", "rxnorm", {"name": "x", "tty": "IN"})
    set_cached("rxnorm:related:55:IN+BN+SCD+SBD", "rxnorm", {"IN": ["x"]})
    set_cached("rxnorm:classes:55", "rxnorm", ["Class A"])

    with patch("backend.services.normalization.rxnorm._get_related") as mock_related, patch(
        "backend.services.normalization.rxnorm._get_drug_classes"
    ) as mock_classes, patch(
        "backend.services.normalization.rxnorm._get_properties"
    ) as mock_properties:
        prefetch_rxnorm_metadata(["55"])
        mock_properties.assert_not_called()
        mock_related.assert_not_called()
        mock_classes.assert_not_called()
