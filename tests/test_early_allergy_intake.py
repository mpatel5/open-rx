"""Tests for RxNorm-driven early allergy intake labels (not DailyMed findings)."""

from backend.services.adaptive.allergy_intake import (
    pharmacologic_allergy_label,
    resolve_early_allergy_labels,
)


def test_pharmacologic_allergy_label_prefers_parenthetical_short_name():
    assert pharmacologic_allergy_label([
        "HMG-CoA Reductase Inhibitors (Statins)",
        "Drug Hypersensitivity",
    ]) == "Statins"


def test_pharmacologic_allergy_label_strips_antibacterial_suffix():
    assert pharmacologic_allergy_label(["Penicillin Antibacterial"]) == "Penicillin"


def test_pharmacologic_allergy_label_skips_non_drug_tags():
    assert pharmacologic_allergy_label(["Drug Hypersensitivity", "Anaphylaxis"]) is None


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
