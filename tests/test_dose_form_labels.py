"""Dose-form labels for medication autocomplete (no soft-rank)."""

from backend.services.normalization.dose_form_labels import (
    annotate_dose_form_labels,
    dose_form_label_from_name,
    dose_form_label_from_texts,
    expand_lookup_name,
    format_labeled_display,
    resolve_name_dose_forms,
)


def test_label_oral_forms():
    assert dose_form_label_from_texts(["Penicillin V Potassium 250 MG Oral Tablet"]) == "oral tablet"
    assert (
        dose_form_label_from_texts(
            ["sulfamethoxazole 400 MG / trimethoprim 80 MG Oral Tablet"]
        )
        == "oral tablet"
    )
    assert dose_form_label_from_texts(["Amoxicillin Oral Suspension"]) == "oral suspension"
    assert dose_form_label_from_texts(["Drug Oral Capsule"]) == "oral capsule"
    assert dose_form_label_from_texts(["Drug Oral Solution"]) == "oral solution"


def test_label_injection_routes():
    assert (
        dose_form_label_from_texts(["Penicillin G Sodium Intravenous Solution"])
        == "IV injection"
    )
    assert dose_form_label_from_texts(["enoxaparin subcutaneous"]) == "subcutaneous injection"
    assert dose_form_label_from_texts(["ceftriaxone intramuscular"]) == "intramuscular injection"
    assert (
        dose_form_label_from_texts(["Penicillin G Sodium 5000000 UNT Injection"])
        == "IV injection"
    )


def test_prefer_oral_over_injectable_when_both_present():
    assert (
        dose_form_label_from_texts(
            [
                "Penicillin G Potassium",
                "penicillin G potassium 250 MG Oral Tablet",
                "penicillin G potassium 1000000 UNT Injection",
            ]
        )
        == "oral tablet"
    )


def test_prefer_specific_long_forms():
    assert (
        dose_form_label_from_texts(["Oral Product", "Drug 250 MG Oral Tablet"])
        == "oral tablet"
    )


def test_unknown_form_no_label():
    assert dose_form_label_from_texts(["Lisinopril"]) is None
    assert dose_form_label_from_texts([]) is None
    assert dose_form_label_from_texts(None) is None
    assert format_labeled_display("Lisinopril", None) == "Lisinopril"
    assert format_labeled_display("Lisinopril", "") == "Lisinopril"


def test_name_heuristics_for_penicillin():
    assert dose_form_label_from_name("Penicillin G Sodium") == "IV injection"
    assert dose_form_label_from_name("pen g sodium") == "IV injection"
    assert dose_form_label_from_name("Penicillin V Potassium") == "oral tablet"
    assert dose_form_label_from_name("pen v potas") == "oral tablet"
    assert dose_form_label_from_name("Penicillin G Potassium") == "oral tablet"
    assert dose_form_label_from_name("Penicillamine") is None


def test_expand_penicillin_abbreviations():
    assert expand_lookup_name("pen g potas") == "penicillin g potassium"
    assert expand_lookup_name("pen g sodium") == "penicillin g sodium"
    assert expand_lookup_name("pen v potas") == "penicillin v potassium"
    assert expand_lookup_name("Penicillin V Potassium") == "Penicillin V Potassium"


def test_format_labeled_display():
    assert (
        format_labeled_display("Penicillin G Sodium", "IV injection")
        == "Penicillin G Sodium (IV injection)"
    )
    assert (
        format_labeled_display("Penicillin V Potassium", "oral tablet")
        == "Penicillin V Potassium (oral tablet)"
    )


def test_annotate_keeps_name_clean_and_labels_display(monkeypatch):
    suggestions = [
        {"name": "Penicillin G Sodium", "display_name": "Penicillin G Sodium", "score": 0.96},
        {"name": "Penicillin V Potassium", "display_name": "Penicillin V Potassium", "score": 0.95},
        {"name": "Penicillamine", "display_name": "Penicillamine", "score": 0.94},
    ]

    forms = {
        "penicillin g sodium": {
            "forms": ["Penicillin G Sodium 5000000 UNT Injection"],
            "dose_form_label": "IV injection",
            "route_hint": "intravenous",
        },
        "penicillin v potassium": {
            "forms": ["Penicillin V Potassium 250 MG Oral Tablet"],
            "dose_form_label": "oral tablet",
            "route_hint": "oral",
        },
        "penicillamine": {
            "forms": [],
            "dose_form_label": None,
            "route_hint": None,
        },
    }

    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.resolve_name_dose_forms",
        lambda name, *, allow_network=True: forms[name.strip().lower()],
    )

    annotated = annotate_dose_form_labels(suggestions, allow_network=True)
    # Order unchanged (no soft-rank).
    assert [row["name"] for row in annotated] == [
        "Penicillin G Sodium",
        "Penicillin V Potassium",
        "Penicillamine",
    ]
    assert [row["score"] for row in annotated] == [0.96, 0.95, 0.94]
    assert annotated[0]["display_name"] == "Penicillin G Sodium (IV injection)"
    assert annotated[0]["dose_form_label"] == "IV injection"
    assert annotated[1]["display_name"] == "Penicillin V Potassium (oral tablet)"
    assert annotated[2]["display_name"] == "Penicillamine"
    assert "dose_form_label" not in annotated[2]
    assert "form_preference" not in annotated[0]


def test_annotate_offline_name_heuristics_no_reorder(monkeypatch):
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.get_cached",
        lambda *args, **kwargs: None,
    )
    suggestions = [
        {"name": "Penicillamine", "score": 1.1},
        {"name": "Penicillin G Sodium", "score": 1.1},
        {"name": "Penicillin G Potassium", "score": 1.1},
        {"name": "Penicillin V Potassium", "score": 1.1},
    ]
    annotated = annotate_dose_form_labels(suggestions, allow_network=False)
    assert [row["name"] for row in annotated] == [
        "Penicillamine",
        "Penicillin G Sodium",
        "Penicillin G Potassium",
        "Penicillin V Potassium",
    ]
    by_name = {row["name"]: row for row in annotated}
    assert by_name["Penicillamine"]["display_name"] == "Penicillamine"
    assert by_name["Penicillin G Sodium"]["display_name"] == "Penicillin G Sodium (IV injection)"
    assert (
        by_name["Penicillin G Potassium"]["display_name"]
        == "Penicillin G Potassium (oral tablet)"
    )
    assert (
        by_name["Penicillin V Potassium"]["display_name"]
        == "Penicillin V Potassium (oral tablet)"
    )


def test_annotate_unknown_form_does_not_crash(monkeypatch):
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.resolve_name_dose_forms",
        lambda name, *, allow_network=True: {
            "forms": [],
            "dose_form_label": None,
            "route_hint": None,
        },
    )
    annotated = annotate_dose_form_labels(
        [{"name": "Mystery Compound X", "score": 0.8}],
        allow_network=True,
    )
    assert len(annotated) == 1
    assert annotated[0]["name"] == "Mystery Compound X"
    assert annotated[0]["display_name"] == "Mystery Compound X"
    assert annotated[0]["score"] == 0.8
    assert "form_preference" not in annotated[0]


def test_resolve_name_dose_forms_offline_neutral(monkeypatch):
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.get_cached",
        lambda *args, **kwargs: None,
    )
    writes = []
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.set_cached",
        lambda *args, **kwargs: writes.append(args),
    )
    result = resolve_name_dose_forms("Lisinopril", allow_network=False)
    assert result["dose_form_label"] is None
    assert "preference" not in result
    assert isinstance(result["forms"], list)
    assert writes == []


def test_resolve_uses_allrelated_when_related_empty(monkeypatch):
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.get_cached",
        lambda *args, **kwargs: None,
    )
    writes = []
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.set_cached",
        lambda *args, **kwargs: writes.append(args),
    )

    import backend.services.normalization.rxnorm as rxnorm

    monkeypatch.setattr(rxnorm, "_get_rxcui", lambda name: "203195")
    monkeypatch.setattr(rxnorm, "_get_related", lambda rxcui, tty="SCD+SBD+DF": {})
    monkeypatch.setattr(
        rxnorm,
        "get_allrelated_concepts",
        lambda rxcui, tty="SCD+SBD+DF": [
            {"name": "Oral Tablet", "tty": "DF"},
            {"name": "penicillin V potassium 250 MG Oral Tablet", "tty": "SCD"},
            {"name": "Oral Product", "tty": "DFG"},
        ],
    )

    result = resolve_name_dose_forms("pen v potas", allow_network=True)
    assert result["dose_form_label"] == "oral tablet"
    assert "Oral Tablet" in result["forms"]
    assert writes


def test_resolve_prefers_related_scd_over_allrelated(monkeypatch):
    """When split /related succeeds, use SCD/DF directly (no allrelated needed)."""
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.get_cached",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.set_cached",
        lambda *args, **kwargs: None,
    )

    import backend.services.normalization.rxnorm as rxnorm

    monkeypatch.setattr(rxnorm, "_get_rxcui", lambda name: "9900")
    monkeypatch.setattr(
        rxnorm,
        "_get_related",
        lambda rxcui, tty="SCD+SBD+DF": {
            "DF": ["Injectable Solution"],
            "SCD": ["penicillin G sodium 100000 UNT/ML Injectable Solution"],
        },
    )

    def _boom_allrelated(*_a, **_k):
        raise AssertionError("allrelated should not run when related has forms")

    monkeypatch.setattr(rxnorm, "get_allrelated_concepts", _boom_allrelated)

    result = resolve_name_dose_forms("Penicillin G Sodium", allow_network=True)
    assert result["dose_form_label"] == "IV injection"
    assert "Injectable Solution" in result["forms"]
    assert result.get("route_hint") == "intravenous"


def test_pen_g_sodium_name_forces_iv_despite_oral_related_noise(monkeypatch):
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.get_cached",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "backend.services.normalization.dose_form_labels.set_cached",
        lambda *args, **kwargs: None,
    )

    import backend.services.normalization.rxnorm as rxnorm

    monkeypatch.setattr(rxnorm, "_get_rxcui", lambda name: "9900")
    monkeypatch.setattr(
        rxnorm,
        "_get_related",
        lambda rxcui, tty="SCD+SBD+DF": {
            "SCD": ["wrong 250 MG Oral Tablet"],
        },
    )

    result = resolve_name_dose_forms("Penicillin G Sodium", allow_network=True)
    assert result["dose_form_label"] == "IV injection"
