"""DailyMed SPL bulk autocomplete for patient medication typeahead."""

import pytest

from backend.spl_bulk_db import (
    _is_allergenic_extract_title,
    autocomplete_medication_names,
    spl_bulk_db_available,
)

requires_spl_bulk = pytest.mark.skipif(
    not spl_bulk_db_available(),
    reason="openrx_spl_bulk.db is not present (gitignored; required for local DailyMed autocomplete)",
)

# Food / environmental allergen names that DailyMed indexes as skin-test extracts.
_FOOD_ALLERGEN_NAMES = {
    "peanut",
    "egg",
    "milk",
    "shrimp",
    "almond",
    "codfish",
    "catfish",
    "tuna fish",
    "cow milk",
    "peanut food",
}


def test_autocomplete_empty_query():
    assert autocomplete_medication_names("") == []


def test_autocomplete_without_db_uses_dailymed_api(monkeypatch):
    """CI / fresh checkouts lack the bulk SPL DB — fall back to live DailyMed."""
    # Return empty local index without poisoning the process-wide name cache.
    monkeypatch.setattr("backend.spl_bulk_db._load_autocomplete_names", lambda: [])

    api_hits = [
        {
            "name": "Lisinopril",
            "display_name": "Lisinopril",
            "source_name": "LISINOPRIL",
            "normalized": True,
            "normalization_reason": "Standardized capitalization",
            "score": 1.04,
            "source": "dailymed_api",
        }
    ]
    called = {"n": 0}

    def fake_api(query, *, limit=8):
        called["n"] += 1
        assert "lisi" in query.lower()
        return api_hits[:limit]

    monkeypatch.setattr(
        "backend.services.evidence.dailymed.autocomplete_dailymed_api",
        fake_api,
    )
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.annotate_dose_form_labels",
        lambda suggestions, *, allow_network=True: list(suggestions),
    )

    hits = autocomplete_medication_names("lisi", limit=8)
    assert called["n"] == 1
    assert [h["name"] for h in hits] == ["Lisinopril"]
    assert hits[0]["source"] == "dailymed_api"


def test_autocomplete_local_present_skips_dailymed_api(monkeypatch):
    """When the local SPL index has hits, do not call the live DailyMed API."""
    monkeypatch.setattr("backend.spl_bulk_db.spl_bulk_db_available", lambda: True)
    monkeypatch.setattr(
        "backend.spl_bulk_db._load_autocomplete_names",
        lambda: [
            {
                "match_key": "lisinopril",
                "name": "Lisinopril",
                "source_name": "lisinopril",
                "display_name": "Lisinopril",
                "normalized": False,
                "normalization_reason": None,
            }
        ],
    )

    def boom(*_args, **_kwargs):
        raise AssertionError("live DailyMed API must not be called when local hits exist")

    monkeypatch.setattr(
        "backend.services.evidence.dailymed.autocomplete_dailymed_api",
        boom,
    )
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.annotate_dose_form_labels",
        lambda suggestions, *, allow_network=True: list(suggestions),
    )

    hits = autocomplete_medication_names("lisi", limit=8)
    assert [h["name"] for h in hits] == ["Lisinopril"]
    assert hits[0]["source"] == "dailymed_spl"


def test_autocomplete_local_empty_falls_back_to_api(monkeypatch):
    """Local DB present but no name matches → live DailyMed backup."""
    monkeypatch.setattr("backend.spl_bulk_db.spl_bulk_db_available", lambda: True)
    monkeypatch.setattr(
        "backend.spl_bulk_db._load_autocomplete_names",
        lambda: [
            {
                "match_key": "aspirin",
                "name": "Aspirin",
                "source_name": "aspirin",
                "display_name": "Aspirin",
                "normalized": False,
                "normalization_reason": None,
            }
        ],
    )
    api_hits = [
        {
            "name": "Zoledronic Acid",
            "display_name": "Zoledronic Acid",
            "source_name": "ZOLEDRONIC ACID",
            "normalized": True,
            "normalization_reason": "Standardized capitalization",
            "score": 1.08,
            "source": "dailymed_api",
        }
    ]
    called = {"n": 0}

    def fake_api(query, *, limit=8):
        called["n"] += 1
        return api_hits[:limit]

    monkeypatch.setattr(
        "backend.services.evidence.dailymed.autocomplete_dailymed_api",
        fake_api,
    )
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.annotate_dose_form_labels",
        lambda suggestions, *, allow_network=True: list(suggestions),
    )

    hits = autocomplete_medication_names("zoledronic", limit=8)
    assert called["n"] == 1
    assert hits[0]["name"] == "Zoledronic Acid"
    assert hits[0]["source"] == "dailymed_api"


def test_autocomplete_local_hits_skip_live_rxnorm(monkeypatch):
    """Typeahead must not open live RxNorm calls (hangs single-worker deploys)."""
    monkeypatch.setattr(
        "backend.spl_bulk_db._load_autocomplete_names",
        lambda: [
            {
                "match_key": "metformin",
                "name": "Metformin",
                "source_name": "metformin",
                "display_name": "Metformin",
                "normalized": False,
                "normalization_reason": None,
            },
            {
                "match_key": "metoprolol",
                "name": "Metoprolol",
                "source_name": "metoprolol",
                "display_name": "Metoprolol",
                "normalized": False,
                "normalization_reason": None,
            },
        ],
    )
    monkeypatch.setattr(
        "backend.services.evidence.dailymed.autocomplete_dailymed_api",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no DailyMed API")),
    )
    seen = {"allow_network": None}

    def fake_annotate(suggestions, *, allow_network=True, **_kwargs):
        seen["allow_network"] = allow_network
        return list(suggestions)

    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.annotate_dose_form_labels",
        fake_annotate,
    )

    hits = autocomplete_medication_names("met", limit=8)
    assert [h["name"] for h in hits] == ["Metformin", "Metoprolol"]
    assert seen["allow_network"] is False


def test_autocomplete_skips_fuzzy_when_prefix_fills_limit(monkeypatch):
    """Common stems must not SequenceMatcher-scan the full catalog."""
    names = [
        {
            "match_key": f"metformin{i}" if i else "metformin",
            "name": f"Metformin{i}" if i else "Metformin",
            "source_name": f"metformin{i}" if i else "metformin",
            "display_name": f"Metformin{i}" if i else "Metformin",
            "normalized": False,
            "normalization_reason": None,
        }
        for i in range(12)
    ]
    # Decoy that would only match via expensive fuzzy similarity.
    names.append(
        {
            "match_key": "zzzzmetzzzz",
            "name": "Zzzzmetzzzz",
            "source_name": "zzzzmetzzzz",
            "display_name": "Zzzzmetzzzz",
            "normalized": False,
            "normalization_reason": None,
        }
    )
    monkeypatch.setattr("backend.spl_bulk_db._load_autocomplete_names", lambda: names)
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.annotate_dose_form_labels",
        lambda suggestions, *, allow_network=True, **_k: list(suggestions),
    )

    import backend.spl_bulk_db as spl

    calls = {"n": 0}
    real_sm = spl.SequenceMatcher

    class CountingMatcher:
        def __init__(self, *args, **kwargs):
            calls["n"] += 1
            self._inner = real_sm(*args, **kwargs)

        def ratio(self):
            return self._inner.ratio()

    monkeypatch.setattr(spl, "SequenceMatcher", CountingMatcher)
    hits = autocomplete_medication_names("metformin", limit=8)
    assert calls["n"] == 0
    assert all(h["name"].lower().startswith("metformin") for h in hits)


def test_short_names_from_dailymed_title():
    from backend.services.evidence.dailymed import short_names_from_dailymed_title

    assert short_names_from_dailymed_title(
        "LISINOPRIL TABLET [REMEDYREPACK INC.]"
    ) == ["LISINOPRIL"]
    assert "PENICILLIN V POTASSIUM" in short_names_from_dailymed_title(
        "PENICILLIN V POTASSIUM TABLET, FILM COATED [REDPHARM DRUG]"
    )
    names = short_names_from_dailymed_title(
        "JANUMET (SITAGLIPTIN AND METFORMIN HYDROCHLORIDE) TABLET, FILM COATED [A-S]"
    )
    assert "JANUMET" in names
    assert short_names_from_dailymed_title("Peanut Allergenic Extract") == []


def test_autocomplete_dailymed_api_maps_hits(monkeypatch):
    from backend.services.evidence.dailymed import autocomplete_dailymed_api

    monkeypatch.setattr(
        "backend.services.evidence.dailymed._fetch_dailymed_spl_hits",
        lambda drug_name, *, pagesize=25: [
            {"title": "LISINOPRIL TABLET [REMEDYREPACK INC.]"},
            {"title": "LISINOPRIL TABLET [COUPLER LLC]"},
            {"title": "LISINOPRIL AND HYDROCHLOROTHIAZIDE TABLET [ACME]"},
        ],
    )
    hits = autocomplete_dailymed_api("lisi", limit=8)
    names = [h["name"] for h in hits]
    assert "Lisinopril" in names
    assert all(h["source"] == "dailymed_api" for h in hits)
    assert all("name" in h and "display_name" in h for h in hits)


def test_autocomplete_dailymed_api_skips_short_queries(monkeypatch):
    from backend.services.evidence.dailymed import autocomplete_dailymed_api

    def boom(*_a, **_k):
        raise AssertionError("must not hit DailyMed for 1–2 character queries")

    monkeypatch.setattr(
        "backend.services.evidence.dailymed._fetch_dailymed_spl_hits",
        boom,
    )
    assert autocomplete_dailymed_api("li", limit=8) == []
    assert autocomplete_dailymed_api("m", limit=8) == []


def test_allergenic_extract_title_detection():
    assert _is_allergenic_extract_title("Allergenic Extract") is True
    assert _is_allergenic_extract_title("Allergenic Extracts") is True
    assert _is_allergenic_extract_title("  ALLERGENIC EXTRACT — Peanut  ") is True
    assert _is_allergenic_extract_title("Aspirin Tablets") is False
    assert _is_allergenic_extract_title("Vitamin D") is False
    assert _is_allergenic_extract_title("") is False
    assert _is_allergenic_extract_title(None) is False


@requires_spl_bulk
def test_spl_bulk_db_available():
    assert spl_bulk_db_available() is True


@requires_spl_bulk
def test_autocomplete_lisinopril_prefix():
    hits = autocomplete_medication_names("lisi", limit=8)
    names = [h["name"].lower() for h in hits]
    assert "lisinopril" in names


@requires_spl_bulk
def test_autocomplete_lisopril_typo():
    hits = autocomplete_medication_names("lisopril", limit=8)
    names = [h["name"].lower() for h in hits]
    assert "lisinopril" in names


@requires_spl_bulk
def test_autocomplete_excludes_food_allergen_extracts():
    """Fish/nuts-style queries must not surface food allergen extracts as meds."""
    for query in ("fish", "nut", "egg", "milk", "peanut"):
        hits = autocomplete_medication_names(query, limit=20)
        names = {h["name"].lower() for h in hits}
        leaked = names & _FOOD_ALLERGEN_NAMES
        assert not leaked, f"{query!r} returned food allergens: {sorted(leaked)}"


@requires_spl_bulk
def test_autocomplete_keeps_vitamins_and_drugs():
    vitamin_hits = [h["name"].lower() for h in autocomplete_medication_names("vitamin", limit=15)]
    assert any(n.startswith("vitamin") for n in vitamin_hits)

    calcium_hits = [h["name"].lower() for h in autocomplete_medication_names("calcium", limit=15)]
    assert any("calcium" in n for n in calcium_hits)

    aspirin_hits = [h["name"].lower() for h in autocomplete_medication_names("aspirin", limit=8)]
    assert "aspirin" in aspirin_hits


@requires_spl_bulk
def test_autocomplete_single_letter_returns_all_prefix():
    from backend.spl_bulk_db import _AUTOCOMPLETE_MAX, _load_autocomplete_names

    prefix = sorted(
        (e for e in _load_autocomplete_names() if e["match_key"].startswith("m")),
        key=lambda e: (len(e["match_key"]), e["match_key"]),
    )
    expected = {e["name"] for e in prefix[:_AUTOCOMPLETE_MAX]}
    hits = autocomplete_medication_names("m", limit=600)
    names = [h["name"] for h in hits]
    assert set(names) == expected
    assert len(names) > 100
    # Label annotation must not drop candidates.
    assert len(names) == len(expected)


@requires_spl_bulk
def test_autocomplete_penicillin_v_dedupes_potasium_typo(monkeypatch):
    """Both SPL spellings exist; patients must only see the corrected display name."""
    monkeypatch.setattr("backend.spl_bulk_db._cached_names", None)
    hits = autocomplete_medication_names("penicillin v", limit=50)
    names = [h["name"] for h in hits]
    lower = [n.lower() for n in names]

    assert "penicillin v potasium" not in lower
    assert any(n == "penicillin v potassium" for n in lower)
    # Display should be title-cased cleaned form.
    assert "Penicillin V Potassium" in names
    assert lower.count("penicillin v potassium") == 1


@requires_spl_bulk
def test_autocomplete_query_with_potasium_typo_resolves(monkeypatch):
    monkeypatch.setattr("backend.spl_bulk_db._cached_names", None)
    hits = autocomplete_medication_names("penicillin v potasium", limit=10)
    names = [h["name"].lower() for h in hits]
    assert "penicillin v potasium" not in names
    assert "penicillin v potassium" in names


@requires_spl_bulk
def test_autocomplete_penicillin_labels_keep_name_order(monkeypatch):
    """Name-match order preserved; labels on display_name; clean name for pick."""
    monkeypatch.setattr("backend.spl_bulk_db._cached_names", None)
    # Typeahead uses allow_network=False — labels come from name heuristics / cache.
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.get_cached",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.set_cached",
        lambda *args, **kwargs: None,
    )
    hits = autocomplete_medication_names("penicillin", limit=20)
    by_name = {h["name"]: h for h in hits}
    required = [
        "Penicillamine",
        "Penicillin G Potassium",
        "Penicillin G Sodium",
        "Penicillin V Potassium",
    ]
    for name in required:
        assert name in by_name, f"missing {name} in {[h['name'] for h in hits]}"

    # Scores/order unchanged by labels — soft-rank must not demote IV below oral.
    assert "form_preference" not in by_name["Penicillin G Sodium"]
    assert by_name["Penicillin G Sodium"]["name"] == "Penicillin G Sodium"
    assert by_name["Penicillin G Sodium"]["display_name"] == "Penicillin G Sodium (IV injection)"
    assert by_name["Penicillin G Potassium"]["display_name"] == "Penicillin G Potassium (oral tablet)"
    assert by_name["Penicillin V Potassium"]["display_name"] == "Penicillin V Potassium (oral tablet)"
    assert by_name["Penicillamine"]["display_name"] == "Penicillamine"
    # Clean name never includes parentheses.
    assert all("(" not in h["name"] for h in hits)
    assert all(h["name"] in h["display_name"] for h in hits if h["name"] in required)


@requires_spl_bulk
def test_autocomplete_lisinoril_typo_resolves_to_lisinopril(monkeypatch):
    monkeypatch.setattr("backend.spl_bulk_db._cached_names", None)
    hits = autocomplete_medication_names("Lisinoril", limit=10)
    names = [h["name"] for h in hits]
    lower = [n.lower() for n in names]
    assert "lisinoril" not in lower
    assert "Lisinopril" in names
    assert lower.count("lisinopril") == 1
