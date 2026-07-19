from unittest.mock import patch

from backend.data.cache_warm_list import load_cache_warm_names
from backend.db_cache import delete_cached, get_cached, set_cached
from backend.pipeline.cache_warm import (
    collect_regimen_warm_names,
    is_drug_fully_cached,
    is_rxnorm_cached,
    warm_names,
    warm_regimen_evidence,
)
from backend.services.normalization.rxnorm import _prefetch_properties, prefetch_rxnorm_metadata


def test_load_cache_warm_names_includes_seed_and_allergens():
    names = load_cache_warm_names()
    lowered = {name.lower() for name in names}
    assert "metformin" in lowered
    assert "penicillin" in lowered
    assert "amitriptyline" in lowered
    assert len(names) == len(lowered)


def test_load_cache_warm_names_can_skip_allergens():
    with_allergens = {n.lower() for n in load_cache_warm_names(include_allergens=True)}
    without = {n.lower() for n in load_cache_warm_names(include_allergens=False)}
    assert "penicillin" in with_allergens
    assert "penicillin" not in without
    assert without.issubset(with_allergens)


def test_is_rxnorm_cached():
    set_cached("rxnorm:lookup:full:metformin", "rxnorm", {"status": "found"})
    assert is_rxnorm_cached("Metformin") is True
    assert is_rxnorm_cached("unknown-drug-xyz") is False


def test_is_drug_fully_cached_without_sections_when_no_match():
    name = "cache-warm-test-drug"
    key = name.lower()
    set_cached(f"rxnorm:lookup:full:{key}", "rxnorm", {"status": "found"})
    set_cached(f"dailymed:search:{key}", "DailyMed", {"primary_match": None})
    set_cached(f"openfda:label_sections:{key}", "openFDA", {})
    set_cached(f"openfda:reaction_frequency:{key}", "openFDA", [])
    assert is_drug_fully_cached(name) is True


def test_is_drug_fully_cached_requires_sections_when_setid_present():
    name = "cache-warm-test-drug-2"
    key = name.lower()
    setid = "cache-warm-test-setid-unique-99999"
    set_cached(f"rxnorm:lookup:full:{key}", "rxnorm", {"status": "found"})
    set_cached(
        f"dailymed:search:{key}",
        "DailyMed",
        {"primary_match": {"setid": setid}},
    )
    set_cached(f"openfda:label_sections:{key}", "openFDA", {})
    set_cached(f"openfda:reaction_frequency:{key}", "openFDA", [])
    delete_cached(f"dailymed:sections:{setid}", "DailyMed")
    assert is_drug_fully_cached(name) is False

    set_cached(f"dailymed:sections:{setid}", "DailyMed", {"sections": {}})
    assert is_drug_fully_cached(name) is True


@patch("backend.pipeline.cache_warm.warm_drug")
def test_warm_names_skip_cached(mock_warm_drug):
    set_cached("rxnorm:lookup:full:cached-drug", "rxnorm", {"status": "found"})
    set_cached("dailymed:search:cached-drug", "DailyMed", {"primary_match": None})
    set_cached("openfda:label_sections:cached-drug", "openFDA", {})
    set_cached("openfda:reaction_frequency:cached-drug", "openFDA", [])

    stats = warm_names(["cached-drug", "fresh-drug"], skip_cached=True, rxnorm_only=True)
    assert stats["skipped"] == 1
    assert stats["warmed"] == 1
    mock_warm_drug.assert_called_once_with("fresh-drug", rxnorm_only=True, dry_run=False)


def test_collect_regimen_warm_names():
    meds = [
        {"generic_name": "Metformin", "raw_name": "metformin 500mg"},
        {"raw_name": "Lisinopril 10 mg"},
    ]
    patient = {"allergies": ["Penicillin (anaphylaxis)", "Sulfa"]}
    names = collect_regimen_warm_names(meds, patient)
    lowered = {n.lower() for n in names}
    assert "metformin" in lowered
    assert "lisinopril 10 mg" in lowered
    assert "penicillin" in lowered
    assert "sulfa" in lowered


@patch("backend.pipeline.cache_warm.warm_names")
def test_warm_regimen_evidence_delegates(mock_warm_names):
    mock_warm_names.return_value = {"warmed": 2, "skipped": 0, "errors": 0, "summaries": []}
    meds = [{"generic_name": "metformin"}]
    patient = {"allergies": ["codeine"]}
    result = warm_regimen_evidence(meds, patient, workers=2, skip_cached=True)
    assert result["warmed"] == 2
    mock_warm_names.assert_called_once()
    args, kwargs = mock_warm_names.call_args
    assert "metformin" in {n.lower() for n in args[0]}
    assert "codeine" in {n.lower() for n in args[0]}
    assert kwargs["workers"] == 2
    assert kwargs["skip_cached"] is True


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
    set_cached("rxnorm:classes:v2:55", "rxnorm", ["Class A"])

    with patch("backend.services.normalization.rxnorm._get_related") as mock_related, patch(
        "backend.services.normalization.rxnorm._get_drug_classes"
    ) as mock_classes, patch(
        "backend.services.normalization.rxnorm._get_properties"
    ) as mock_properties:
        prefetch_rxnorm_metadata(["55"])
        mock_properties.assert_not_called()
        mock_related.assert_not_called()
        mock_classes.assert_not_called()
