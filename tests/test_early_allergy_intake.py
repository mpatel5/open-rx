"""Tests for regimen-level allergy questionnaire options (DailyMed-grounded)."""

from backend.services.adaptive.allergy_intake import (
    extract_allergen_concepts_from_label,
    pharmacologic_allergy_label,
    rank_allergy_autocomplete_candidates,
    resolve_allergy_options,
    resolve_early_allergy_labels,
)
from backend.services.normalization.rxnorm import _is_pharmacologic_class_entry
from backend.services.safety.allergies import _build_allergy_profile


def test_pharmacologic_allergy_label_prefers_parenthetical_short_name():
    assert pharmacologic_allergy_label([
        "HMG-CoA Reductase Inhibitors (Statins)",
        "Drug Hypersensitivity",
    ]) == "Statins"


def test_pharmacologic_allergy_label_strips_antibacterial_suffix():
    assert pharmacologic_allergy_label(["Penicillin Antibacterial"]) == "Penicillin"


def test_pharmacologic_allergy_label_skips_non_drug_tags():
    assert pharmacologic_allergy_label(["Drug Hypersensitivity", "Anaphylaxis"]) is None


def test_pharmacologic_allergy_label_rejects_pregnancy_for_lisinopril_classes():
    """Regression: MED-RT DISEASE tag Pregnancy must never become the allergy prompt."""
    label = pharmacologic_allergy_label([
        "Angioedema",
        "Diabetic Nephropathies",
        "Drug Hypersensitivity",
        "Heart Failure",
        "Hypertension",
        "Pregnancy",
        "Decreased Blood Pressure",
        "Lisinopril",
        "Angiotensin-converting Enzyme Inhibitors",
    ])
    assert label is not None
    assert "pregnancy" not in label.lower()
    assert "hypersensitivity" not in label.lower()
    assert "hypertension" not in label.lower()
    assert "angiotensin" in label.lower() or "ace" in label.lower()


def test_pharmacologic_allergy_label_prefers_penicillins_chem_class():
    assert pharmacologic_allergy_label([
        "Drug Hypersensitivity",
        "Pregnancy",
        "Transpeptidase Inhibitors",
        "Penicillins",
        "Amoxicillin",
    ]) == "Penicillins"


def test_pharmacologic_allergy_label_falls_back_when_only_disease_tags():
    assert pharmacologic_allergy_label([
        "Pregnancy",
        "Hypertension",
        "Drug Hypersensitivity",
        "Decreased Blood Pressure",
    ]) is None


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
    result = resolve_allergy_options(["Lisinopril"])
    labels_out = [o["label"] for o in result["options"]]
    assert not any("pregnancy" in label.lower() for label in labels_out)
    assert not any("hypersensitivity" in label.lower() for label in labels_out)
    # Without ACE language in the allergy sections, no ACE chip from RxNorm either.
    assert "ACE inhibitors" not in labels_out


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
        "backend.services.safety.allergies.lookup_drug_name",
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
        "backend.services.safety.allergies.lookup_drug_name",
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
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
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
    assert labels == ["Another medication", "No known drug allergies"]


def test_resolve_early_allergy_labels_uses_rxnorm_class(monkeypatch):
    def fake_lookup(name, **_kwargs):
        if "penicillin" in name.lower():
            return {
                "status": "found",
                "related_concepts": ["Penicillin Antibacterial", "Drug Hypersensitivity"],
            }
        return {"status": "not_found", "related_concepts": []}

    monkeypatch.setattr(
        "backend.services.normalization.rxnorm.lookup_drug_name",
        fake_lookup,
    )
    items = resolve_early_allergy_labels(["Penicillin G Potassium", "mystery-herb"])
    assert items[0]["medication"] == "Penicillin G Potassium"
    assert items[0]["allergen_label"] == "Penicillin"
    assert items[0]["source"] == "rxnorm"
    assert items[1]["medication"] == "mystery-herb"
    assert items[1]["allergen_label"] == "mystery-herb"
    assert items[1]["source"] == "medication"


def test_resolve_early_allergy_labels_dedupes_shared_class(monkeypatch):
    def fake_lookup(name, **_kwargs):
        return {
            "status": "found",
            "related_concepts": ["Penicillin Antibacterial"],
        }

    monkeypatch.setattr(
        "backend.services.normalization.rxnorm.lookup_drug_name",
        fake_lookup,
    )
    items = resolve_early_allergy_labels(["Penicillin G Potassium", "Amoxicillin"])
    assert len(items) == 1
    assert items[0]["allergen_label"] == "Penicillin"


def test_resolve_early_allergy_labels_lisinopril_skips_pregnancy(monkeypatch):
    def fake_lookup(name, **_kwargs):
        return {
            "status": "found",
            "related_concepts": [
                "Pregnancy",
                "Drug Hypersensitivity",
                "Hypertension",
                "Angiotensin-converting Enzyme Inhibitors",
            ],
        }

    monkeypatch.setattr(
        "backend.services.normalization.rxnorm.lookup_drug_name",
        fake_lookup,
    )
    items = resolve_early_allergy_labels(["Lisinopril"])
    assert len(items) == 1
    assert items[0]["allergen_label"] == "Angiotensin-converting Enzyme Inhibitors"
    assert items[0]["source"] == "rxnorm"


def test_pharmacologic_allergy_label_losartan_skips_pregnancy_ci_with():
    """ARB pregnancy MED-RT ci_with must not become the early-allergy label."""
    label = pharmacologic_allergy_label([
        "Pregnancy",
        "Drug Hypersensitivity",
        "Hypertension",
        "Diabetic Nephropathies",
        "Angiotensin 2 Receptor Antagonists",
    ])
    assert label is not None
    assert "pregnancy" not in label.lower()
    assert "hypersensitivity" not in label.lower()
    assert "angiotensin" in label.lower() or "receptor" in label.lower()


def test_pharmacologic_allergy_label_isotretinoin_skips_pregnancy():
    label = pharmacologic_allergy_label([
        "Pregnancy",
        "Drug Hypersensitivity",
        "Retinoids",
        "Isotretinoin",
    ])
    assert label == "Retinoids"


def test_pharmacologic_allergy_label_methotrexate_skips_pregnancy():
    label = pharmacologic_allergy_label([
        "Pregnancy",
        "Lactation",
        "Drug Hypersensitivity",
        "Folic Acid Antagonists",
        "Methotrexate",
    ])
    assert label is not None
    assert "pregnancy" not in label.lower()
    assert "lactation" not in label.lower()
    assert "folic" in label.lower() or "antagonist" in label.lower()


def test_resolve_early_allergy_labels_teratogen_meds_skip_pregnancy(monkeypatch):
    catalog = {
        "losartan": [
            "Pregnancy",
            "Drug Hypersensitivity",
            "Hypertension",
            "Angiotensin 2 Receptor Antagonists",
        ],
        "isotretinoin": [
            "Pregnancy",
            "Drug Hypersensitivity",
            "Retinoids",
        ],
        "methotrexate": [
            "Pregnancy",
            "Lactation",
            "Drug Hypersensitivity",
            "Folic Acid Antagonists",
        ],
    }

    def fake_lookup(name, **_kwargs):
        key = name.strip().lower()
        concepts = catalog.get(key)
        if not concepts:
            return {"status": "not_found", "related_concepts": []}
        return {"status": "found", "related_concepts": concepts}

    monkeypatch.setattr(
        "backend.services.normalization.rxnorm.lookup_drug_name",
        fake_lookup,
    )
    items = resolve_early_allergy_labels(["Losartan", "Isotretinoin", "Methotrexate"])
    assert len(items) == 3
    for item in items:
        assert "pregnancy" not in item["allergen_label"].lower()
        assert "lactation" not in item["allergen_label"].lower()
        assert "hypersensitivity" not in item["allergen_label"].lower()
        assert item["source"] == "rxnorm"
    labels = {item["allergen_label"].lower() for item in items}
    assert any("angiotensin" in label or "receptor" in label for label in labels)
    assert "retinoids" in labels
    assert any("folic" in label or "antagonist" in label for label in labels)
