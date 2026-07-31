"""Allergy conflict detection — DailyMed label-based (offline)."""

from unittest.mock import patch

from backend.services.clinical.allergy_detection import (
    _build_allergy_profile,
    _class_name_to_search_terms,
    _find_allergy_sentence,
    _scan_label_sections,
    detect_allergy_conflicts,
    enrich_allergy_finding_with_medlineplus,
    medlineplus_indicates_allergy_concern,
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


def test_medlineplus_indicates_allergy_concern_requires_allergen_and_cue():
    profile = {
        "original": "Penicillin",
        "label": "penicillin",
        "ingredients": {"penicillin"},
        "label_search_terms": {"penicillin", "penicillins"},
    }
    assert medlineplus_indicates_allergy_concern(AMOXICILLIN_MEDLINEPLUS, profile)
    assert not medlineplus_indicates_allergy_concern(AMOXICILLIN_MEDLINEPLUS_UNCLEAR, profile)
    cue_only = {
        **AMOXICILLIN_MEDLINEPLUS,
        "summary_excerpt": "Tell your doctor if you have any allergies.",
    }
    assert not medlineplus_indicates_allergy_concern(cue_only, profile)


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
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = detect_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] >= 1
    assert any(c["match_type"] == "dailymed_label" for c in result["conflicts"])
    assert not any(c.get("match_type") == "drug_class" for c in result["conflicts"])
    assert result["conflicts"][0]["medlineplus_status"] == "unavailable"


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=(
            {"penicillin"},
            {"penicillin", "penicillins", "penicillin antibacterial"},
            {"7980"},
        ),
    ):
        result = detect_allergy_conflicts(meds, ["Penicillin G Sodium"])
    assert result["allergy_conflict_count"] == 0
    assert result["conflicts"] == []

    with patch(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result2 = detect_allergy_conflicts(meds, ["Penicillin"])
    assert result2["allergy_conflict_count"] == 0


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = detect_allergy_conflicts(meds, ["Penicillin"])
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
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"amoxicillin"}, {"amoxicillin", "penicillin", "penicillins"}, set()),
    ):
        result = detect_allergy_conflicts(meds, ["Amoxicillin"])
    assert result["allergy_conflict_count"] >= 1
    assert any(c["match_type"] == "ingredient" for c in result["conflicts"])


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
            "backend.services.clinical.allergy_detection.lookup_drug_name",
            return_value={
                "status": "found",
                "generic_name": "penicillin v",
                "synonym": "penicillin v potassium",
                "related": {"IN": ["penicillin v"]},
                "related_concepts": ["Penicillin Antibacterial"],
                "ingredient_rxcuis": ["7984"],
            },
        ):
            result = detect_allergy_conflicts(meds, [allergy])
        assert result["allergy_conflict_count"] >= 1, allergy
        assert any(c["match_type"] == "dailymed_label" for c in result["conflicts"]), allergy


def test_no_allergies_returns_empty():
    result = detect_allergy_conflicts([{"status": "found", "generic_name": "aspirin"}], [])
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
    with patch("backend.services.clinical.allergy_detection.lookup_drug_name") as mock_lookup:
        profile = _build_allergy_profile("Amoxicillin", meds)
        mock_lookup.assert_not_called()
    assert "amoxicillin" in profile["ingredients"]
    assert "penicillin" in profile["label_search_terms"]
    assert "drug hypersensitivity" not in profile["label_search_terms"]


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_sulfonamide_allergy_via_dailymed_label_not_catalog(mock_sections, _mock_mp):
    """Sulfa allergy matches label language — not curated crosswalk to HCTZ/etc."""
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
    result = detect_allergy_conflicts(meds, ["Sulfonamide"])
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
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
    result = detect_allergy_conflicts(meds, ["Furosemide (rash)"])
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
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = detect_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] == 1
    conflict = result["conflicts"][0]
    assert conflict["medlineplus_status"] == "supports"
    assert len(conflict["supporting_references"]) == 1
    assert conflict["supporting_references"][0]["url"].endswith("/a685001.html")
    assert conflict["evidence_source"] == "DailyMed"
    mock_mp.assert_called()


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = detect_allergy_conflicts(meds, ["Penicillin"])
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
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_medlineplus_only_creates_allergy_finding(mock_sections, mock_openfda, mock_mp):
    """DailyMed miss + MedlinePlus allergen×allergy cues → finding (OR path)."""
    empty_label = {
        "contraindications": ["No known drug-specific contraindications listed."],
        "warnings": [],
        "boxed_warning": [],
        "hypersensitivity": [],
        "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-empty",
    }
    mock_sections.return_value = empty_label
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "amoxicillin",
        "raw_name": "Amoxil",
        "rxcui": "723",
        "related": {"IN": ["amoxicillin"]},
    }]
    with patch(
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = detect_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] == 1
    conflict = result["conflicts"][0]
    assert conflict["match_type"] == "medlineplus_allergy"
    assert conflict["evidence_source"] == "MedlinePlus"
    assert conflict["evidence_domain"] == "Medication Safety"
    assert conflict["medlineplus_status"] == "supports"
    primary = conflict["evidence"][0]
    assert "medlineplus" in (primary.get("source") or "").lower()
    mock_mp.assert_called()


@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_unrelated_medlineplus_page_does_not_invent_finding(
    mock_sections, mock_openfda,
):
    """Generic allergy boilerplate without the patient allergen → no finding."""
    mock_sections.return_value = LABETALOL_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "labetalol",
        "raw_name": "Labetalol",
        "rxcui": "6185",
        "related": {"IN": ["labetalol"]},
    }]
    unrelated_mp = {
        "found": True,
        "title": "Labetalol",
        "document_title": "Labetalol",
        "reference_url": "https://medlineplus.gov/druginfo/meds/a682192.html",
        "summary_excerpt": (
            "Tell your doctor if you have any allergies to medications or foods."
        ),
        "is_drug_page": True,
    }
    with patch(
        "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
        return_value=unrelated_mp,
    ):
        with patch(
            "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
            return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
        ):
            result = detect_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] == 0
    assert result["conflicts"] == []


@patch("backend.services.evidence.medlineplus.fetch_medlineplus_drug", return_value=None)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_neither_dailymed_nor_medlineplus_no_finding(mock_sections, mock_openfda, mock_mp):
    """Neither DailyMed allergen hit nor MedlinePlus → no finding."""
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
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = detect_allergy_conflicts(meds, ["Penicillin"])
    assert result["allergy_conflict_count"] == 0
    assert result["conflicts"] == []
    mock_mp.assert_called()


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS_UNCLEAR,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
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
        "backend.services.clinical.allergy_detection._expand_allergy_via_rxnorm",
        return_value=({"penicillin"}, {"penicillin", "penicillins"}, set()),
    ):
        result = detect_allergy_conflicts(meds, ["Penicillin"])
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


SULFAMETHOXAZOLE_LABEL = {
    "contraindications": [
        "Sulfamethoxazole and trimethoprim is contraindicated in patients with a known "
        "hypersensitivity to trimethoprim or sulfonamides."
    ],
    "warnings": [],
    "boxed_warning": [],
    "hypersensitivity": [
        "Fatalities associated with the administration of sulfonamides have occurred "
        "due to severe reactions including Stevens-Johnson syndrome and anaphylaxis."
    ],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-smx-tmp",
}

SULFA_MEDLINEPLUS = {
    "found": True,
    "title": "Sulfamethoxazole and Trimethoprim",
    "document_title": "Sulfamethoxazole and Trimethoprim",
    "reference_url": "https://medlineplus.gov/druginfo/meds/a682255.html",
    "summary_excerpt": (
        "Tell your doctor if you are allergic to sulfa drugs or trimethoprim."
    ),
    "is_drug_page": True,
}


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=SULFA_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_sulfa_allergy_bactrim_one_finding_dailymed_primary(
    mock_sections, mock_openfda, mock_mp,
):
    """Sulfa × Bactrim → exactly one finding; DailyMed primary; MedlinePlus secondary."""
    mock_sections.return_value = SULFAMETHOXAZOLE_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "sulfamethoxazole / trimethoprim",
        "raw_name": "Sulfamethoxazole And Trimethoprim DS",
        "rxcui": "198335",
        "related": {"IN": ["sulfamethoxazole", "trimethoprim"]},
        "ingredient_rxcuis": ["10180", "10829"],
    }]
    allergy = {
        "allergy": "Sulfa antibiotics",
        "reported_allergen": "Sulfa antibiotics",
        "input_method": "label_derived_option",
        "source": "DailyMed+MedlinePlus",
        "id": "sulfa",
    }
    result = detect_allergy_conflicts(meds, [allergy])
    assert result["allergy_conflict_count"] == 1
    conflict = result["conflicts"][0]
    assert conflict["evidence_source"] == "DailyMed"
    assert conflict["evidence_domain"] == "Medication Safety"
    assert conflict["label_excerpt"]
    assert "sulfonamide" in conflict["label_excerpt"].lower() or "hypersensitivity" in (
        conflict["label_excerpt"] or ""
    ).lower()
    assert conflict["supporting_references"]
    assert conflict["supporting_references"][0]["source"] == "MedlinePlus"
    assert conflict["supporting_references"][0]["role"] == "patient_education"
    # Primary evidence item is DailyMed — never MedlinePlus.
    primary = conflict["evidence"][0]
    assert "medlineplus" not in (primary.get("source") or "").lower()
    assert (
        "dailymed" in (primary.get("source") or "").lower()
        or primary.get("source_type") == "label"
    )
    assert any(
        "medlineplus" in (e.get("source") or "").lower()
        for e in conflict["evidence"][1:]
    )
    mock_mp.assert_called()


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=SULFA_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_dailymed_present_keeps_dailymed_primary_not_medlineplus(
    mock_sections, mock_openfda, _mock_mp,
):
    """When DailyMed hits, Medication Safety catalog keeps DailyMed as primary."""
    from backend.services.reports.safety_issues import build_medication_safety_report
    from backend.services.findings.adapters import collect_pipeline_findings
    from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
    from backend.services.clinical.contraindication_detection import detect_contraindications

    mock_sections.return_value = SULFAMETHOXAZOLE_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "sulfamethoxazole / trimethoprim",
        "raw_name": "Sulfamethoxazole And Trimethoprim DS",
        "rxcui": "198335",
        "related": {"IN": ["sulfamethoxazole", "trimethoprim"]},
        "ingredient_rxcuis": ["10180", "10829"],
    }]
    allergy = {
        "allergy": "Sulfa antibiotics",
        "reported_allergen": "Sulfa antibiotics",
        "input_method": "label_derived_option",
        "source": "DailyMed",
        "id": "sulfa",
    }
    patient = {"allergies": [allergy]}
    with patch(
        "backend.services.clinical.contraindication_detection._get_label_sections_for_med",
        return_value=SULFAMETHOXAZOLE_LABEL,
    ):
        allergy_report = detect_allergy_conflicts(meds, [allergy])
        contra_report = detect_contraindications(meds, patient)

    safety = build_medication_safety_report(
        contra_report,
        {"adjustments": []},
        allergy_report,
        {"interactions": []},
        medications=meds,
        patient=patient,
    )
    sulfa_findings = [
        f
        for med in safety.get("medications") or []
        for f in med.get("findings") or []
        if "sulfamethoxazole" in (med.get("medication") or "").lower()
    ]
    # One allergy finding — not an allergy + hypersensitivity contraindication twin.
    assert len(sulfa_findings) == 1
    assert sulfa_findings[0]["finding_type"] == "allergy_conflict"
    assert sulfa_findings[0]["evidence_source"] == "DailyMed"
    evidence_order = [e.get("source") for e in sulfa_findings[0].get("evidence") or []]
    assert evidence_order
    assert "medlineplus" not in (evidence_order[0] or "").lower()

    catalog = build_findings_catalog_from_findings(
        collect_pipeline_findings(medication_safety_report=safety)
    )
    allergy_entries = [
        e for e in catalog.values()
        if e.get("finding_type") == "allergy_conflict"
        and "sulfamethoxazole" in (e.get("medication") or "").lower()
    ]
    assert len(allergy_entries) == 1
    assert allergy_entries[0]["evidence_source"] == "DailyMed"
    assert allergy_entries[0]["evidence_source"] != "MedlinePlus"


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=AMOXICILLIN_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_ingredient_identity_uses_dailymed_excerpt_when_available(
    mock_sections, mock_openfda, _mock_mp,
):
    """Penicillin identity match prefers DailyMed CI/hypersensitivity excerpt as primary."""
    pen_label = {
        "contraindications": [
            "A history of a hypersensitivity reaction to any penicillin is a contraindication."
        ],
        "warnings": [],
        "boxed_warning": [],
        "hypersensitivity": [],
        "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-pen-g",
    }
    mock_sections.return_value = pen_label
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "penicillin g sodium",
        "raw_name": "Penicillin G Sodium",
        "rxcui": "7980",
        "related": {"IN": ["penicillin g"]},
        "ingredient_rxcuis": ["7980"],
    }]
    allergy = {
        "allergy": "Penicillin or related antibiotics",
        "reported_allergen": "Penicillin or related antibiotics",
        "input_method": "label_derived_option",
        "source": "DailyMed",
        "id": "penicillin",
    }
    result = detect_allergy_conflicts(meds, [allergy])
    assert result["allergy_conflict_count"] == 1
    conflict = result["conflicts"][0]
    assert conflict["evidence_source"] == "DailyMed"
    assert conflict["label_excerpt"]
    assert "penicillin" in conflict["label_excerpt"].lower()
    assert conflict["source"] == "FDA DailyMed SPL"
    primary = conflict["evidence"][0]
    assert "dailymed" in (primary.get("source") or "").lower()
    assert primary.get("evidence_excerpt")
    # Identity may appear as a mechanism note, not the only Source.
    assert any(
        "rxnorm" in (e.get("source") or "").lower()
        for e in conflict["evidence"]
    )


@patch(
    "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
    return_value=SULFA_MEDLINEPLUS,
)
@patch("backend.pipeline.cache.get_openfda_label_sections")
@patch("backend.services.clinical.allergy_detection._get_label_sections_for_med")
def test_allergy_actions_expose_both_dailymed_and_medlineplus_links(
    mock_sections, mock_openfda, _mock_mp,
):
    """Catalog → frontend actions keep clickable DailyMed + MedlinePlus URLs."""
    from backend.api import extract_actions
    from backend.services.findings.adapters import collect_pipeline_findings
    from backend.services.reports.finding_catalog import build_findings_catalog_from_findings
    from backend.services.reports.safety_issues import build_medication_safety_report
    from backend.services.clinical.contraindication_detection import detect_contraindications

    mock_sections.return_value = SULFAMETHOXAZOLE_LABEL
    mock_openfda.return_value = {}
    meds = [{
        "status": "found",
        "generic_name": "sulfamethoxazole / trimethoprim",
        "raw_name": "Sulfamethoxazole And Trimethoprim DS",
        "rxcui": "198335",
        "related": {"IN": ["sulfamethoxazole", "trimethoprim"]},
        "ingredient_rxcuis": ["10180", "10829"],
    }]
    allergy = {
        "allergy": "Sulfa antibiotics",
        "reported_allergen": "Sulfa antibiotics",
        "input_method": "label_derived_option",
        "source": "DailyMed",
        "id": "sulfa",
    }
    patient = {"allergies": [allergy]}
    with patch(
        "backend.services.clinical.contraindication_detection._get_label_sections_for_med",
        return_value=SULFAMETHOXAZOLE_LABEL,
    ):
        allergy_report = detect_allergy_conflicts(meds, [allergy])
        contra_report = detect_contraindications(meds, patient)

    safety = build_medication_safety_report(
        contra_report,
        {"adjustments": []},
        allergy_report,
        {"interactions": []},
        medications=meds,
        patient=patient,
    )
    catalog = build_findings_catalog_from_findings(
        collect_pipeline_findings(medication_safety_report=safety)
    )
    actions = extract_actions({"recommendations": []}, findings_catalog=catalog)
    assert len(actions) == 1
    action = actions[0]
    assert action["evidence_domain"] == "Medication Safety"
    assert action["evidence_source"] == "DailyMed"
    assert action["medlineplus_status"] == "supports"
    assert action["supporting_references"]
    assert action["supporting_references"][0]["source"] == "MedlinePlus"

    urls = []
    for item in action.get("evidence") or []:
        url = item.get("reference_url") or item.get("url")
        if url:
            urls.append(url)
    for ref in action.get("supporting_references") or []:
        url = ref.get("url") or ref.get("reference_url")
        if url:
            urls.append(url)
    assert any("dailymed.nlm.nih.gov" in u for u in urls)
    assert any("medlineplus.gov" in u for u in urls)

    # Evidence rows keep distinct URLs (no DailyMed fallback on MedlinePlus).
    mp_rows = [
        item for item in (action.get("evidence") or [])
        if "medlineplus" in str(item.get("source") or "").lower()
    ]
    assert mp_rows
    for row in mp_rows:
        url = row.get("reference_url") or row.get("url") or ""
        assert "medlineplus.gov" in url
        assert "dailymed" not in url
        assert (row.get("role") or "") == "patient_education"


LISINOPRIL_ACE_LABEL = {
    "contraindications": [
        "Lisinopril is contraindicated in patients with a history of angioedema or "
        "hypersensitivity related to previous treatment with an angiotensin converting "
        "enzyme inhibitor."
    ],
    "warnings": [],
    "boxed_warning": [],
    "hypersensitivity": [],
    "_reference_url": "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=test-lisinopril",
}


def test_ace_inhibitor_chip_matches_lisinopril_ace_label_language():
    """ACE inhibitor chip must match SPL wording like 'angiotensin converting enzyme inhibitor'."""
    meds = [{
        "status": "found",
        "generic_name": "lisinopril",
        "raw_name": "Lisinopril 5 mg tablet",
    }]
    allergy = {
        "allergy": "ACE inhibitors",
        "input_method": "label_derived_option",
        "concept_id": "ace_inhibitors",
        "source": "DailyMed",
    }
    with patch(
        "backend.services.evidence.medlineplus.fetch_medlineplus_drug",
        return_value=None,
    ), patch(
        "backend.services.clinical.allergy_detection._get_label_sections_for_med",
        return_value=LISINOPRIL_ACE_LABEL,
    ):
        result = detect_allergy_conflicts(meds, [allergy])
    assert result["allergy_conflict_count"] == 1
    conflict = result["conflicts"][0]
    assert conflict["medication"] == "lisinopril"
    assert "angiotensin converting enzyme inhibitor" in (conflict.get("label_excerpt") or "").lower()
