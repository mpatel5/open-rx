"""Soft-rank medication autocomplete toward outpatient dose forms."""

from backend.services.normalization.outpatient_form_rank import (
    apply_outpatient_soft_rank,
    classify_form_strings,
    classify_form_text,
    preference_score_delta,
    resolve_name_dose_forms,
)


def test_classify_oral_boost():
    assert classify_form_text("Penicillin V Potassium 250 MG Oral Tablet") == "boost"
    assert classify_form_text("sulfamethoxazole 400 MG / trimethoprim 80 MG Oral Tablet") == "boost"
    assert classify_form_text("Amoxicillin Oral Suspension") == "boost"
    assert classify_form_text("enoxaparin subcutaneous") == "boost"
    assert classify_form_text("ceftriaxone intramuscular") == "boost"


def test_classify_iv_demote():
    assert classify_form_text("Penicillin G Sodium Intravenous Solution") == "demote"
    assert classify_form_text("Vancomycin in Dextrose Intravenous Infusion") == "demote"
    assert classify_form_text("Drug 1 MG/ML Injectable Solution Intravenous") == "demote"
    assert classify_form_text("Penicillin G Sodium 5000000 UNT Injection") == "demote"


def test_classify_unknown_neutral():
    assert classify_form_text("Lisinopril") == "neutral"
    assert classify_form_text("") == "neutral"
    assert classify_form_strings([]) == "neutral"
    assert classify_form_strings(None) == "neutral"


def test_classify_mixed_forms_prefers_boost():
    assert (
        classify_form_strings(
            [
                "Ciprofloxacin 500 MG Oral Tablet",
                "Ciprofloxacin 400 MG/200 ML Intravenous Solution",
            ]
        )
        == "boost"
    )


def test_soft_rank_oral_above_iv(monkeypatch):
    suggestions = [
        {
            "name": "Penicillin G Sodium",
            "display_name": "Penicillin G Sodium",
            "score": 0.96,
        },
        {
            "name": "Penicillin V Potassium",
            "display_name": "Penicillin V Potassium",
            "score": 0.95,
        },
        {
            "name": "Sulfamethoxazole / Trimethoprim",
            "display_name": "Sulfamethoxazole / Trimethoprim",
            "score": 0.94,
        },
    ]

    forms = {
        "penicillin g sodium": {
            "forms": ["Penicillin G Sodium 5000000 UNT Injection"],
            "preference": "demote",
            "dose_form_hint": "Penicillin G Sodium 5000000 UNT Injection",
            "route_hint": "injectable",
        },
        "penicillin v potassium": {
            "forms": ["Penicillin V Potassium 250 MG Oral Tablet"],
            "preference": "boost",
            "dose_form_hint": "Penicillin V Potassium 250 MG Oral Tablet",
            "route_hint": "oral",
        },
        "sulfamethoxazole / trimethoprim": {
            "forms": ["sulfamethoxazole / trimethoprim Oral Tablet"],
            "preference": "boost",
            "dose_form_hint": "sulfamethoxazole / trimethoprim Oral Tablet",
            "route_hint": "oral",
        },
    }

    def fake_resolve(name, *, allow_network=True):
        return forms[name.strip().lower()]

    monkeypatch.setattr(
        "backend.services.normalization.outpatient_form_rank.resolve_name_dose_forms",
        fake_resolve,
    )

    ranked = apply_outpatient_soft_rank(suggestions, allow_network=True)
    names = [row["name"] for row in ranked]
    assert names.index("Penicillin V Potassium") < names.index("Penicillin G Sodium")
    assert names.index("Sulfamethoxazole / Trimethoprim") < names.index("Penicillin G Sodium")
    assert ranked[0]["form_preference"] == "boost"
    assert any(row["name"] == "Penicillin G Sodium" for row in ranked)
    assert any(row.get("dose_form_hint") for row in ranked)


def test_soft_rank_unknown_form_does_not_crash(monkeypatch):
    monkeypatch.setattr(
        "backend.services.normalization.outpatient_form_rank.resolve_name_dose_forms",
        lambda name, *, allow_network=True: {
            "forms": [],
            "preference": "neutral",
            "dose_form_hint": None,
            "route_hint": None,
        },
    )
    ranked = apply_outpatient_soft_rank(
        [{"name": "Mystery Compound X", "score": 0.8}],
        allow_network=True,
    )
    assert len(ranked) == 1
    assert ranked[0]["name"] == "Mystery Compound X"
    assert ranked[0]["form_preference"] == "neutral"
    assert ranked[0]["score"] == 0.8
    assert preference_score_delta("neutral") == 0.0


def test_resolve_name_dose_forms_offline_neutral(monkeypatch):
    monkeypatch.setattr(
        "backend.services.normalization.outpatient_form_rank.get_cached",
        lambda *args, **kwargs: None,
    )
    writes = []
    monkeypatch.setattr(
        "backend.services.normalization.outpatient_form_rank.set_cached",
        lambda *args, **kwargs: writes.append(args),
    )
    result = resolve_name_dose_forms("Lisinopril", allow_network=False)
    assert result["preference"] == "neutral"
    assert isinstance(result["forms"], list)
    # Offline name-only path must not poison the RxNorm forms cache.
    assert writes == []
