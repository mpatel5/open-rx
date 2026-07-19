"""Tests for RxNorm-driven early allergy intake labels (not DailyMed findings)."""

from backend.services.adaptive.allergy_intake import (
    pharmacologic_allergy_label,
    resolve_early_allergy_labels,
)
from backend.services.normalization.rxnorm import _is_pharmacologic_class_entry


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
