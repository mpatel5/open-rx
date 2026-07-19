"""Allergy conflict detection — DailyMed label-based (offline)."""

from unittest.mock import patch

from backend.services.safety.allergies import (
    _build_allergy_profile,
    _class_name_to_search_terms,
    _find_allergy_sentence,
    _scan_label_sections,
    check_allergy_conflicts,
    enrich_allergy_finding_with_medlineplus,
)


CEPHALEXIN_LABEL = {
    "contraindications": [
        "Hypersensitivity to cephalexin or other beta-lactam antibiotics (penicillins and cephalosporins)."
    ],
    "warnings": [],
    "boxed_warning": [],
    "hypersensitivity": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-cephalexin",
}

AMOXICILLIN_LABEL = {
    "contraindications": [
        "A history of a serious hypersensitivity reaction (e.g., anaphylaxis or Stevens-Johnson syndrome) "
        "to amoxicillin or to other beta-lactams (e.g., penicillins or cephalosporins) is a contraindication."
    ],
    "warnings": [],
    "boxed_warning": [],
    "hypersensitivity": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-amoxicillin",
}

LABETALOL_LABEL = {
    "contraindications": [
        "Labetalol hydrochloride tablets are contraindicated in bronchial asthma, "
        "overt cardiac failure, greater-than-first-degree heart block, cardiogenic shock, "
        "and severe bradycardia."
    ],
    "warnings": [
        "Hypersensitivity reactions, including anaphylaxis, have been reported."
    ],
    "boxed_warning": [],
    "hypersensitivity": [
        "Hypersensitivity reactions, including anaphylaxis, have been reported with labetalol."
    ],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-labetalol",
}

AMOXICILLIN_MEDLINEPLUS = {
    "found": True,
    "title": "Amoxicillin",
    "document_title": "Amoxicillin",
    "reference_url": "https://medlineplus.gov/druginfo/meds/a685001.html",
    "summary_excerpt": (
        "Amoxicillin is used to treat certain infections caused by bacteria. "
        "Tell your doctor if you are allergic to penicillin or cephalosporin antibiotics."
    ),
    "is_drug_page": True,
}

AMOXICILLIN_MEDLINEPLUS_UNCLEAR = {
    "found": True,
    "title": "Amoxicillin",
    "document_title": "Amoxicillin",
    "reference_url": "https://medlineplus.gov/druginfo/meds/a685001.html",
    "summary_excerpt": "Amoxicillin is used to treat bacterial infections.",
    "is_drug_page": True,
}


def test_find_allergy_sentence_in_label_excerpt():
    text = (
        "Hypersensitivity to cephalexin or other beta-lactam antibiotics "
        "(penicillins and cephalosporins)."
    )
    hit = _find_allergy_sentence(text, ["penicillin", "beta-lactam"])
    assert hit is not None
    assert "penicillin" in hit.lower()


def test_scan_label_sections_uses_fda_excerpt():
    profile = _build_allergy_profile("Penicillin")
    med = {
        "status": "found",
        "generic_name": "cephalexin",
        "raw_name": "Keflex",
        "rxcui": "123",
    }
    hit = _scan_label_sections(profile, CEPHALEXIN_LABEL, med)
    assert hit is not None
    assert hit["match_type"] == "dailymed_label"
    assert hit["label_excerpt"]
    assert "penicillin" in hit["label_excerpt"].lower()


def test_drug_hypersensitivity_class_name_not_a_search_term():
    assert _class_name_to_search_terms("Drug Hypersensitivity") == set()
    assert _class_name_to_search_terms("Pregnancy") == set()
    assert _class_name_to_search_terms("Hypertension Indication") == set()
    assert "penicillin" in _class_name_to_search_terms("Penicillin Antibacterial")


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_penicillin_allergy_cephalexin_via_label(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = CEPHALEXIN_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "cephalexin",
        "raw_name": "Keflex",
        "rxcui": "197381",
        "related": {"IN": ["cephalexin"]},
        "related_concepts": ["Cephalosporin Antibacterial", "Drug Hypersensitivity"],
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = check_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] >= 1
    assert any(c["match_type"] == "dailymed_label" for c in result["conflicts"])
    assert not any(c.get("match_type") == "drug_class" for c in result["conflicts"])
    assert result["conflicts"][0]["medlineplus_status"] == "unavailable"


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_labetalol_penicillin_no_finding_despite_shared_medrt_tag(mock_sections, mock_openfda, _mock_mp):
    """Regression: shared MED-RT 'Drug Hypersensitivity' must not create an allergy finding."""
    mock_sections.return_value = LABETALOL_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "labetalol",
        "raw_name": "Labetalol Hydrochloride 200 mg",
        "rxcui": "6185",
        "related": {"IN": ["labetalol"]},
        "related_concepts": ["Beta-Adrenergic Blocker", "Drug Hypersensitivity"],
        "ingredient_rxcuis": ["6185"],
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=(
            {"penicillin"},
            {"penicillin", "penicillins", "penicillin antibacterial"},
            {"7980"},
        ),
    ):
        result = check_allergy_conflicts(meds, ["Penicillin G Sodium"])
    assert result["allergy_conflict_count"] == 0
    assert result["conflicts"] == []

    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result2 = check_allergy_conflicts(meds, ["Penicillin"])
    assert result2["allergy_conflict_count"] == 0


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_penicillin_allergy_amoxicillin_via_label(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = AMOXICILLIN_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial", "Drug Hypersensitivity"],
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = check_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] >= 1
    conflict = next(c for c in result["conflicts"] if c["match_type"] == "dailymed_label")
    assert conflict["medlineplus_status"] == "supports"
    assert conflict["supporting_references"]
    assert conflict["supporting_references"][0]["source"] == "MedlinePlus"
    assert conflict["supporting_references"][0]["role"] == "patient_education"
    assert conflict["evidence_source"] == "DailyMed"
    assert any("medlineplus" in (e.get("source") or "").lower() for e in conflict["evidence"])
    assert any(
        "dailymed" in (e.get("source") or "").lower() or e.get("source_type") == "label"
        for e in conflict["evidence"]
    )


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_direct_ingredient_match(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = {}
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial"],
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"amoxicillin"}, {"amoxicillin", "penicillin", "penicillins"}, set()),
    ):
        result = check_allergy_conflicts(meds, ["Amoxicillin"])
    assert result["allergy_conflict_count"] >= 1
    assert any(c["match_type"] == "ingredient" for c in result["conflicts"])


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_pcn_and_pen_vk_normalize_to_penicillin_label_terms(mock_sections, mock_openfda, _mock_mp):
    mock_sections.return_value = CEPHALEXIN_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "cephalexin",
        "raw_name": "Keflex",
        "rxcui": "197381",
        "related": {"IN": ["cephalexin"]},
    }]
    for allergy in ("PCN", "Pen VK"):
        with patch(
            "backend.services.safety.allergies.lookup_drug_name",
            return_value={
                "status": "found",
                "generic_name": "penicillin v",
                "synonym": "penicillin v potassium",
                "related": {"IN": ["penicillin v"]},
                "related_concepts": ["Penicillin Antibacterial"],
                "ingredient_rxcuis": ["7984"],
            },
        ):
            result = check_allergy_conflicts(meds, [allergy])
        assert result["allergy_conflict_count"] >= 1, allergy
        assert any(c["match_type"] == "dailymed_label" for c in result["conflicts"]), allergy


def test_no_allergies_returns_empty():
    result = check_allergy_conflicts([{"status": "found", "generic_name": "aspirin"}], [])
    assert result["allergy_conflict_count"] == 0
    assert result["allergy_caution_count"] == 0
    assert result["cautions"] == []


def test_allergy_profile_reuses_medication_rxnorm():
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
        "related_concepts": ["Penicillin Antibacterial"],
    }]
    with patch("backend.services.safety.allergies.lookup_drug_name") as mock_lookup:
        profile = _build_allergy_profile("Amoxicillin", meds)
        mock_lookup.assert_not_called()
    assert "amoxicillin" in profile["ingredients"]
    assert "penicillin" in profile["label_search_terms"]
    assert "drug hypersensitivity" not in profile["label_search_terms"]


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_sulfonamide_allergy_via_dailymed_label_not_catalog(mock_sections, _mock_mp):
    """Sulfa allergy findings require DailyMed label language — no curated crosswalk."""
    sulfamethoxazole_label = {
        "contraindications": [
            "Sulfamethoxazole and trimethoprim is contraindicated in patients with a known "
            "hypersensitivity to trimethoprim or sulfonamides."
        ],
        "warnings": [],
        "boxed_warning": [],
        "hypersensitivity": [],
        "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-smx",
    }
    empty_label = {
        "contraindications": [],
        "warnings": [],
        "boxed_warning": [],
        "hypersensitivity": [],
    }

    def _sections_for_med(med, *args, **kwargs):
        name = (med.get("generic_name") or "").lower()
        if name == "sulfamethoxazole":
            return sulfamethoxazole_label
        return empty_label

    mock_sections.side_effect = _sections_for_med
    meds = [
        {
            "status": "found",
            "generic_name": "warfarin",
            "raw_name": "Warfarin 5 mg",
            "rxcui": "11289",
            "related": {"IN": ["warfarin"]},
            "related_concepts": ["Vitamin K Antagonist"],
        },
        {
            "status": "found",
            "generic_name": "sulfamethoxazole",
            "raw_name": "Bactrim DS",
            "rxcui": "10180",
            "related": {"IN": ["sulfamethoxazole", "trimethoprim"]},
            "related_concepts": ["Sulfonamide Antibacterial"],
        },
        {
            "status": "found",
            "generic_name": "hydrochlorothiazide",
            "raw_name": "HCTZ 25 mg",
            "rxcui": "5487",
            "related": {"IN": ["hydrochlorothiazide"]},
            "related_concepts": ["Thiazide Diuretic"],
        },
        {
            "status": "found",
            "generic_name": "metformin",
            "raw_name": "Metformin 1000 mg",
            "rxcui": "6809",
            "related": {"IN": ["metformin"]},
            "related_concepts": ["Biguanide"],
        },
    ]
    result = check_allergy_conflicts(meds, ["Sulfonamide"])
    conflict_meds = {c["medication"] for c in result["conflicts"]}
    caution_meds = {c["medication"] for c in result["cautions"]}
    assert "warfarin" not in conflict_meds | caution_meds
    assert "metformin" not in conflict_meds | caution_meds
    # HCTZ is not flagged without sulfonamide language on its DailyMed label.
    assert "hydrochlorothiazide" not in conflict_meds | caution_meds
    assert "sulfamethoxazole" in conflict_meds
    assert result["allergy_conflict_count"] == 1
    assert result["allergy_caution_count"] == 0
    assert result["conflicts"][0]["match_type"] == "dailymed_label"
    assert result["conflicts"][0]["source"] == "FDA DailyMed SPL"


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_specific_ingredient_allergy_is_high_confidence(mock_sections, _mock_mp):
    mock_sections.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "furosemide",
        "raw_name": "Furosemide 40 mg",
        "rxcui": "4603",
        "related": {"IN": ["furosemide"]},
        "related_concepts": ["Loop Diuretic"],
    }]
    result = check_allergy_conflicts(meds, ["Furosemide (rash)"])
    assert result["allergy_conflict_count"] == 1
    assert result["allergy_caution_count"] == 0
    assert result["conflicts"][0]["confidence"] == "high"
    assert result["conflicts"][0]["match_type"] == "ingredient"


def test_sulfa_drugs_synonym_expands_label_search_terms():
    profile = _build_allergy_profile("Sulfa drugs (rash)")
    assert profile.get("sulfonamide_mode") is None
    assert "sulfonamide" in profile["label_search_terms"]
    assert "sulfonamides" in profile["label_search_terms"]
    assert "sulfa" in profile["label_search_terms"]
    # No curated ingredient roster injected into the allergy profile.
    assert "sulfamethoxazole" not in profile["ingredients"]
    assert "hydrochlorothiazide" not in profile["ingredients"]


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_dailymed_hit_medlineplus_supports_enrichment(mock_sections, mock_openfda, mock_mp):
    """DailyMed hit + MedlinePlus available → primary DailyMed + supporting MedlinePlus."""
    mock_sections.return_value = AMOXICILLIN_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = check_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] == 1
    conflict = result["conflicts"][0]
    assert conflict["medlineplus_status"] == "supports"
    assert len(conflict["supporting_references"]) == 1
    assert conflict["supporting_references"][0]["url"].endswith("/a685001.html")
    assert conflict["evidence_source"] == "DailyMed"
    mock_mp.assert_called()


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_dailymed_hit_medlineplus_unavailable_still_finds(mock_sections, mock_openfda, _mock_mp):
    """DailyMed hit + MedlinePlus missing → finding still generated with unavailable status."""
    mock_sections.return_value = AMOXICILLIN_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = check_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] == 1
    conflict = result["conflicts"][0]
    assert conflict["medlineplus_status"] == "unavailable"
    assert conflict["supporting_references"] == []
    assert conflict["match_type"] == "dailymed_label"
    assert conflict["label_excerpt"]


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_dailymed_miss_no_finding_even_if_medlineplus_mentions_allergy(
    mock_sections, mock_openfda, mock_mp,
):
    """DailyMed miss → no finding even when MedlinePlus would mention allergy."""
    mock_sections.return_value = LABETALOL_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "labetalol",
        "raw_name": "Labetalol",
        "rxcui": "6185",
        "related": {"IN": ["labetalol"]},
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = check_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] == 0
    assert result["conflicts"] == []
    mock_mp.assert_not_called()


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS_UNCLEAR,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.safety.allergies._get_label_sections_for_med")
def test_medlineplus_unclear_never_suppresses_finding(mock_sections, mock_openfda, _mock_mp):
    """MedlinePlus mismatch / unclear must not hide a DailyMed-backed finding."""
    mock_sections.return_value = AMOXICILLIN_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
    }]
    with patch(
        "backend.services.safety.allergies._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = check_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] == 1
    conflict = result["conflicts"][0]
    assert conflict["medlineplus_status"] == "unclear"
    assert conflict["supporting_references"]
    assert conflict["label_excerpt"]


def test_enrich_allergy_finding_with_medlineplus_direct():
    conflict = {
        "allergy": "Penicillin",
        "medication": "amoxicillin",
        "rxcui": "723",
        "match_type": "dailymed_label",
        "source": "FDA DailyMed SPL",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test",
        "label_excerpt": "Hypersensitivity to penicillins.",
    }
    profile = {
        "original": "Penicillin",
        "label": "penicillin",
        "ingredients": {"penicillin"},
        "label_search_terms": {"penicillin", "penicillins"},
    }
    with patch(
        "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
        return_value=AMOXICILLIN_MEDLINEPLUS,
    ):
        enriched = enrich_allergy_finding_with_medlineplus(conflict, profile)
    assert enriched["medlineplus_status"] == "supports"
    assert enriched["supporting_references"][0]["role"] == "patient_education"
