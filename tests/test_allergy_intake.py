"""Tests for regimen-level allergy questionnaire options (DailyMed → MedlinePlus)."""

from backend.services.adaptive.allergy_intake import (
    extract_allergen_concepts_from_label,
    extract_allergen_concepts_from_med_identity,
    extract_allergen_concepts_from_medlineplus,
    rank_allergy_autocomplete_candidates,
    resolve_allergy_options,
)
from backend.services.normalization.rxnorm import _is_pharmacologic_class_entry
from backend.services.clinical.allergy_detection import _build_allergy_profile


def test_is_pharmacologic_class_entry_filters_disease_and_ingredient():
    assert _is_pharmacologic_class_entry({
        "rela": "ci_with",
        "rxclassMinConceptItem": {"className": "Pregnancy", "classType": "DISEASE"},
    }) is False
    assert _is_pharmacologic_class_entry({
        "rela": "has_ingredient",
        "rxclassMinConceptItem": {"className": "Lisinopril", "classType": "CHEM"},
    }) is False
    assert _is_pharmacologic_class_entry({
        "rela": "has_moa",
        "rxclassMinConceptItem": {
            "className": "Angiotensin-converting Enzyme Inhibitors",
            "classType": "MOA",
        },
    }) is True
    assert _is_pharmacologic_class_entry({
        "rela": "ci_chemclass",
        "rxclassMinConceptItem": {"className": "Penicillins", "classType": "CHEM"},
    }) is True


def test_extract_allergen_concepts_from_amoxicillin_style_label():
    text = (
        "AMOXICILLIN is contraindicated in patients who have experienced a serious "
        "hypersensitivity reaction (e.g., anaphylaxis or Stevens-Johnson syndrome) "
        "to AMOXICILLIN or to other beta-lactam antibiotics (e.g., penicillins and "
        "cephalosporins)."
    )
    concepts = extract_allergen_concepts_from_label(text)
    ids = {c["id"] for c in concepts}
    assert "penicillin" in ids
    assert "cephalosporin" in ids
    labels = {c["label"] for c in concepts}
    assert "Penicillin or related antibiotics" in labels
    assert not any("pregnancy" in c["label"].lower() for c in concepts)


def test_extract_allergen_concepts_from_bactrim_and_ace_labels():
    sulfa = (
        "SULFAMETHOXAZOLE AND TRIMETHOPRIM is contraindicated in patients with a "
        "known hypersensitivity to trimethoprim or sulfonamides."
    )
    ace = (
        "Lisinopril is contraindicated in patients who are hypersensitive to this "
        "product or ACE inhibitors. Do not use in pregnancy."
    )
    sulfa_ids = {c["id"] for c in extract_allergen_concepts_from_label(sulfa)}
    ace_ids = {c["id"] for c in extract_allergen_concepts_from_label(ace)}
    assert "sulfa" in sulfa_ids
    assert "ace_inhibitors" in ace_ids
    # Pregnancy appears in ACE label but must not become a concept chip.
    assert "pregnancy" not in ace_ids
    assert not any(
        "pregnancy" in c["label"].lower()
        for c in extract_allergen_concepts_from_label(ace)
    )


def test_extract_allergen_concepts_from_med_identity_classic_drugs():
    pen_ids = {
        c["id"] for c in extract_allergen_concepts_from_med_identity("Penicillin G Sodium")
    }
    assert pen_ids == {"penicillin"}
    assert all(
        c["source"] == "identity"
        for c in extract_allergen_concepts_from_med_identity("Penicillin G Sodium")
    )
    amox_ids = {c["id"] for c in extract_allergen_concepts_from_med_identity("Amoxicillin")}
    assert amox_ids == {"penicillin"}
    assert {c["id"] for c in extract_allergen_concepts_from_med_identity("Penicillin V")} == {
        "penicillin"
    }
    assert {c["id"] for c in extract_allergen_concepts_from_med_identity("Bactrim DS")} == {
        "sulfa"
    }
    assert {c["id"] for c in extract_allergen_concepts_from_med_identity("Lisinopril")} == {
        "ace_inhibitors"
    }
    assert extract_allergen_concepts_from_med_identity("Metformin") == []


def test_extract_allergen_concepts_from_medlineplus_requires_allergy_cues():
    with_cues = (
        "Penicillin G injection: tell your doctor if you are allergic to penicillin "
        "or have had a serious allergic reaction to this medicine."
    )
    concepts = extract_allergen_concepts_from_medlineplus(with_cues)
    assert {c["id"] for c in concepts} == {"penicillin"}
    assert all(c["source"] == "MedlinePlus" for c in concepts)

    # Title-only / dosing text without hypersensitivity cues must not invent chips.
    assert extract_allergen_concepts_from_medlineplus("Penicillin G Sodium injection") == []


def test_resolve_allergy_options_regimen_chips(monkeypatch):
    labels = {
        "amoxicillin": {
            "contraindications": [
                "Contraindicated in patients with hypersensitivity to penicillins "
                "or other beta-lactam antibiotics."
            ],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
        "lisinopril": {
            "contraindications": [
                "Hypersensitivity to lisinopril or other ACE inhibitors. "
                "Do not use during pregnancy."
            ],
            "warnings": ["Pregnancy: ACE inhibitors can cause fetal injury."],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
        "metformin": {
            "contraindications": ["Severe renal impairment."],
            "warnings": ["Lactic acidosis warning."],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
        "bactrim": {
            "contraindications": [
                "Known hypersensitivity to sulfonamides or trimethoprim."
            ],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
    }

    def fake_sections(med, **_kwargs):
        key = (med.get("generic_name") or med.get("raw_name") or "").lower()
        return labels.get(key, {})

    def fail_if_rxnorm(*_args, **_kwargs):
        raise AssertionError("RxNorm must not drive allergy chip generation")

    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._get_label_sections_for_med",
        fake_sections,
    )
    monkeypatch.setattr(
        "backend.services.normalization.rxnorm.lookup_drug_name",
        fail_if_rxnorm,
    )
    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._fetch_medlineplus_for_med",
        lambda *_args, **_kwargs: None,
    )

    result = resolve_allergy_options(
        ["Amoxicillin", "Lisinopril", "Metformin", "Bactrim"]
    )
    options = result["options"]
    labels_out = [o["label"] for o in options]
    kinds = {o["id"]: o["kind"] for o in options}
    sources = {o["id"]: o["source"] for o in options if o["kind"] == "class"}

    assert "Penicillin or related antibiotics" in labels_out
    assert "Sulfa antibiotics" in labels_out
    assert "ACE inhibitors" in labels_out
    assert "Any medication in your current list" in labels_out
    assert "Another medication" in labels_out
    assert "No known drug allergies" in labels_out
    assert not any("pregnancy" in label.lower() for label in labels_out)
    assert not any("hypersensitivity" in label.lower() for label in labels_out)
    assert kinds["nkda"] == "nkda"
    assert kinds["other"] == "other"
    assert kinds["current_list"] == "medication"
    assert kinds["penicillin"] == "class"
    assert sources["penicillin"] == "DailyMed"
    assert sources["sulfa"] == "DailyMed"
    assert sources["ace_inhibitors"] == "DailyMed"


def test_resolve_allergy_options_penicillin_g_identity_when_label_and_mp_empty(monkeypatch):
    """Regimen with Penicillin G Sodium must still yield a penicillin chip.

    Some DailyMed SPLs for penicillin products have empty hypersensitivity /
    contraindications sections. When MedlinePlus is also unavailable, classic
    allergen identity is the tertiary backstop.
    """
    labels = {
        "lisinopril": {
            "contraindications": [
                "Hypersensitivity to lisinopril or other ACE inhibitors. "
                "Do not use during pregnancy."
            ],
            "warnings": ["Pregnancy: ACE inhibitors can cause fetal injury."],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
        "bactrim ds": {
            "contraindications": [
                "Known hypersensitivity to sulfonamides or trimethoprim."
            ],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
        # Empty allergy sections — reproduces the live Penicillin G Sodium SPL.
        "penicillin g sodium": {
            "contraindications": [],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
    }

    def fake_sections(med, **_kwargs):
        key = (med.get("generic_name") or med.get("raw_name") or "").lower()
        return labels.get(key, {})

    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._get_label_sections_for_med",
        fake_sections,
    )
    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._fetch_medlineplus_for_med",
        lambda *_args, **_kwargs: None,
    )

    result = resolve_allergy_options(
        ["Lisinopril", "Penicillin G Sodium", "Bactrim DS"]
    )
    options = result["options"]
    labels_out = [o["label"] for o in options]
    by_id = {o["id"]: o for o in options}

    assert "Penicillin or related antibiotics" in labels_out
    assert "Sulfa antibiotics" in labels_out
    assert "ACE inhibitors" in labels_out
    assert "Any medication in your current list" in labels_out
    assert "Another medication" in labels_out
    assert "No known drug allergies" in labels_out
    assert not any("pregnancy" in label.lower() for label in labels_out)
    assert "Penicillin G Sodium" in by_id["penicillin"]["medications"]
    assert "Bactrim DS" in by_id["sulfa"]["medications"]
    assert "Lisinopril" in by_id["ace_inhibitors"]["medications"]
    assert by_id["penicillin"]["source"] == "identity"
    assert by_id["sulfa"]["source"] == "DailyMed"
    assert by_id["ace_inhibitors"]["source"] == "DailyMed"


def test_resolve_allergy_options_medlineplus_gap_fills_empty_dailymed(monkeypatch):
    """DailyMed empty + MedlinePlus penicillin allergy → MedlinePlus-sourced chip.

    Identity still gates acceptance so Metformin cannot invent penicillin from MP.
    """
    labels = {
        "penicillin g sodium": {
            "contraindications": [],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
        "metformin": {
            "contraindications": ["Severe renal impairment."],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
    }
    mp_records = {
        "Penicillin G Sodium": {
            "title": "Penicillin G Sodium Injection",
            "summary_excerpt": (
                "Tell your doctor if you are allergic to penicillin or have ever "
                "had a serious allergic reaction to a penicillin antibiotic."
            ),
            "reference_url": "https://medlineplus.gov/druginfo/meds/a682512.html",
        },
        "Metformin": {
            "title": "Metformin",
            "summary_excerpt": (
                "Tell your doctor if you are allergic to penicillin or any other "
                "medicines before taking metformin."
            ),
            "reference_url": "https://medlineplus.gov/druginfo/meds/a696005.html",
        },
    }

    def fake_sections(med, **_kwargs):
        key = (med.get("generic_name") or med.get("raw_name") or "").lower()
        return labels.get(key, {})

    def fake_mp(med_name, **_kwargs):
        return mp_records.get(str(med_name or "").strip())

    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._get_label_sections_for_med",
        fake_sections,
    )
    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._fetch_medlineplus_for_med",
        fake_mp,
    )

    result = resolve_allergy_options(["Penicillin G Sodium", "Metformin"])
    by_id = {o["id"]: o for o in result["options"]}
    labels_out = [o["label"] for o in result["options"]]

    assert "Penicillin or related antibiotics" in labels_out
    assert by_id["penicillin"]["source"] == "MedlinePlus"
    assert "Penicillin G Sodium" in by_id["penicillin"]["medications"]
    # Metformin MP boilerplate mentioning penicillin must not invent a chip alone.
    assert by_id["penicillin"]["medications"] == ["Penicillin G Sodium"]
    # Common chips always appear; only penicillin is regimen-supported here.
    assert by_id["sulfa"]["source"] == "common"
    assert not by_id["sulfa"].get("medications")
    assert "ACE inhibitors" not in labels_out


def test_resolve_allergy_options_dailymed_plus_medlineplus_upgrades_source(monkeypatch):
    """When both layers support a class, source is DailyMed+MedlinePlus."""
    labels = {
        "lisinopril": {
            "contraindications": [
                "Hypersensitivity to lisinopril or other ACE inhibitors."
            ],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
    }

    def fake_sections(med, **_kwargs):
        return labels["lisinopril"]

    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._get_label_sections_for_med",
        fake_sections,
    )
    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._fetch_medlineplus_for_med",
        lambda *_a, **_k: {
            "title": "Lisinopril",
            "summary_excerpt": (
                "Tell your doctor if you are allergic to ACE inhibitors such as "
                "lisinopril, or if you have had angioedema."
            ),
        },
    )

    result = resolve_allergy_options(["Lisinopril"])
    by_id = {o["id"]: o for o in result["options"]}
    assert by_id["ace_inhibitors"]["source"] == "DailyMed+MedlinePlus"


def test_resolve_allergy_options_never_uses_rxnorm_medrt_as_chip_source(monkeypatch):
    """Pregnancy / Hypersensitivity MED-RT tags must never appear as chips."""

    def fake_sections(med, **_kwargs):
        return {
            "contraindications": ["Do not use during pregnancy."],
            "warnings": ["Pregnancy category warning."],
            "boxed_warning": [],
            "hypersensitivity": [],
        }

    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._get_label_sections_for_med",
        fake_sections,
    )
    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._fetch_medlineplus_for_med",
        lambda *_args, **_kwargs: None,
    )
    # Metformin is not a classic allergen identity; pregnancy text alone must
    # not invent class chips (and must never surface Pregnancy as a chip).
    result = resolve_allergy_options(["Metformin"])
    labels_out = [o["label"] for o in result["options"]]
    by_id = {o["id"]: o for o in result["options"]}
    assert not any("pregnancy" in label.lower() for label in labels_out)
    assert not any("hypersensitivity" in label.lower() for label in labels_out)
    assert "ACE inhibitors" not in labels_out
    # Common self-report chips remain; they are not regimen-derived from metformin.
    assert by_id["penicillin"]["source"] == "common"
    assert by_id["sulfa"]["source"] == "common"
    assert "penicillin" not in (
        {c["id"] for c in extract_allergen_concepts_from_med_identity("Metformin")}
    )

def test_rank_allergy_autocomplete_prefers_ingredient_and_brand_over_dose_forms(monkeypatch):
    def fake_collapse(rxcui, tty, display):
        mapping = {
            "1": {
                "rxcui": "1",
                "name": "amoxicillin",
                "normalized_name": "amoxicillin",
                "term_type": "IN",
                "reported_allergen": "amoxicillin",
            },
            "2": {
                "rxcui": "2",
                "name": "Augmentin",
                "normalized_name": "Augmentin",
                "term_type": "BN",
                "reported_allergen": "Augmentin",
            },
            "3": None,  # SCD dose form collapsed away when no IN available in this stub
        }
        return mapping.get(str(rxcui))

    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._collapse_to_ingredient_or_brand",
        fake_collapse,
    )
    ranked = rank_allergy_autocomplete_candidates([
        {
            "rxcui": "3",
            "normalized_name": "Amoxicillin 500 MG Oral Tablet",
            "term_type": "SCD",
            "score": 100,
        },
        {
            "rxcui": "1",
            "normalized_name": "amoxicillin",
            "term_type": "IN",
            "score": 80,
        },
        {
            "rxcui": "2",
            "normalized_name": "Augmentin",
            "term_type": "BN",
            "score": 70,
        },
    ])
    names = [row["name"] for row in ranked]
    assert names[0] == "amoxicillin"
    assert "Augmentin" in names
    assert not any("500 MG" in name for name in names)


def test_label_derived_chip_profile_skips_rxnorm_rename(monkeypatch):
    def fail_rxnorm(*_args, **_kwargs):
        raise AssertionError("chip allergies must not be RxNorm-renamed")

    monkeypatch.setattr(
        "backend.services.clinical.allergy_detection.lookup_drug_name",
        fail_rxnorm,
    )
    profile = _build_allergy_profile({
        "allergy": "Penicillin or related antibiotics",
        "source": "DailyMed",
        "input_method": "label_derived_option",
        "concept_id": "penicillin",
    })
    assert profile["original"] == "Penicillin or related antibiotics"
    assert profile["input_method"] == "label_derived_option"
    assert "penicillin" in profile["label_search_terms"]
    assert "penicillins" in profile["label_search_terms"]


def test_rxnorm_autocomplete_allergy_profile_uses_rxcui(monkeypatch):
    def fake_lookup(name, **_kwargs):
        return {
            "status": "found",
            "generic_name": "amoxicillin / clavulanate",
            "related": {"IN": ["amoxicillin", "clavulanate"], "BN": ["Augmentin"]},
            "ingredient_rxcuis": ["723"],
        }

    monkeypatch.setattr(
        "backend.services.clinical.allergy_detection.lookup_drug_name",
        fake_lookup,
    )
    profile = _build_allergy_profile({
        "reported_allergen": "Augmentin",
        "normalized_name": "amoxicillin / clavulanate",
        "rxcui": "19711",
        "input_method": "rxnorm_autocomplete",
        "original_typed_text": "Augm",
    })
    assert profile["original"] == "Augmentin"
    assert "723" in profile["ingredient_rxcuis"] or "19711" in profile["ingredient_rxcuis"]
    assert "amoxicillin" in profile["ingredients"]


def test_patient_reported_text_allergy_profile_keeps_raw(monkeypatch):
    def fake_expand(allergy, medications=None):
        cleaned = str(allergy or "").strip().lower()
        return set(), ({cleaned} if cleaned else set()), set()

    monkeypatch.setattr(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        fake_expand,
    )
    profile = _build_allergy_profile({
        "reported_allergen": "mystery herb blend",
        "input_method": "patient_reported_text",
        "normalized_name": None,
        "rxcui": None,
    })
    assert profile["original"] == "mystery herb blend"
    assert profile["input_method"] == "patient_reported_text"
    assert "mystery herb blend" in profile["label_search_terms"]


def test_resolve_allergy_options_empty_meds_still_offers_nkda_other():
    result = resolve_allergy_options([])
    labels = [o["label"] for o in result["options"]]
    assert labels == [
        "Penicillin or related antibiotics",
        "Sulfa antibiotics",
        "Aspirin or salicylates",
        "NSAIDs",
        "Another medication",
        "No known drug allergies",
    ]


def test_resolve_allergy_options_ignores_label_cross_talk(monkeypatch):
    """Zolpidem labels mentioning opioids must not invent an opioid chip."""
    labels = {
        "zolpidem": {
            "contraindications": [
                "Avoid use with opioids and other CNS depressants."
            ],
            "warnings": ["Opioid coadministration increases overdose risk."],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
        "ibuprofen": {
            "contraindications": [
                "Hypersensitivity to ibuprofen or other NSAIDs. "
                "Patients with aspirin-sensitive asthma."
            ],
            "warnings": [],
            "boxed_warning": [],
            "hypersensitivity": [],
        },
    }

    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._get_label_sections_for_med",
        lambda med, **_kwargs: labels.get(
            (med.get("generic_name") or med.get("raw_name") or "").lower(), {}
        ),
    )
    monkeypatch.setattr(
        "backend.services.adaptive.allergy_intake._fetch_medlineplus_for_med",
        lambda *_args, **_kwargs: None,
    )

    result = resolve_allergy_options(["Zolpidem", "Ibuprofen", "Atorvastatin", "Lisinopril"])
    by_id = {o["id"]: o for o in result["options"]}
    assert "opioid" not in by_id
    assert "arb" not in by_id
    assert "cephalosporin" not in by_id
    assert by_id["nsaid"]["medications"] == ["Ibuprofen"]
    assert by_id["ace_inhibitors"]["medications"] == ["Lisinopril"]
    assert by_id["statin"]["medications"] == ["Atorvastatin"]
    # Common chips always present.
    assert by_id["penicillin"]["source"] in {"common", "DailyMed", "identity"}
    assert by_id["sulfa"]["source"] in {"common", "DailyMed", "identity"}
