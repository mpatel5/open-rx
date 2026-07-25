"""Pregnant patient + TMP-SMX/Bactrim must emit pregnancy safety findings.

DailyMed label text (embryofetal toxicity / contraindicated in pregnant patients /
kernicterus) drives the flag — no curated pregnancy rules catalog.

Pregnancy safety is OR across DailyMed, MotherToBaby, and MedlinePlus (with
pregnancy cues): any one alone can fire adaptive follow-ups and findings
(agreement not required).
"""

from unittest.mock import patch

from backend.services.adaptive.engine import evaluate_adaptive_intake
from backend.services.adaptive.signals import extract_label_signals
from backend.services.evidence.mothertobaby import mothertobaby_indicates_pregnancy_concern
from backend.services.clinical.reproductive_safety_detection import (
    build_reproductive_safety_report,
    medlineplus_indicates_pregnancy_concern,
)
from tests.med_fixtures import test_med as _med


BACTRIM_PREGNANCY_LABEL = {
    "contraindications": [
        "Sulfamethoxazole and trimethoprim is also contraindicated in pregnant "
        "patients and nursing mothers, because sulfonamides pass the placenta "
        "and are excreted in the milk and may cause kernicterus."
    ],
    "warnings": [
        "WARNINGS Embryofetal Toxicity Some epidemiologic studies suggest that "
        "exposure to sulfamethoxazole and trimethoprim during pregnancy may be "
        "associated with an increased risk of congenital malformations, "
        "particularly neural tube defects. If sulfamethoxazole and trimethoprim "
        "is used during pregnancy, the patient should be advised of the "
        "potential hazards to the fetus."
    ],
    "dosage_and_administration": [
        "Usual adult dosage for urinary tract infection is 1 DS tablet every "
        "12 hours for 10 to 14 days. Duration of therapy depends on the indication."
    ],
}

PEN_V_LABEL_NO_PREGNANCY = {
    "contraindications": [
        "A history of a previous hypersensitivity reaction to any penicillin is "
        "a contraindication."
    ],
    "warnings": [
        "Serious and occasionally fatal hypersensitivity reactions have been "
        "reported in patients on penicillin therapy."
    ],
    "dosage_and_administration": [
        "125 to 250 mg every 6 to 8 hours for 10 days."
    ],
}

# Weak / non-matching DailyMed text — no _PREGNANCY_STRONG phrases.
WEAK_LABEL_NO_PREGNANCY_PHRASES = {
    "contraindications": [
        "Known hypersensitivity to any component of this product."
    ],
    "warnings": [
        "Use caution in patients with renal impairment."
    ],
    "dosage_and_administration": [
        "Take as directed by your healthcare provider."
    ],
}

BACTRIM_MTB = {
    "found": True,
    "pregnancy_summary": (
        "This sheet is about exposure to sulfamethoxazole-trimethoprim in "
        "pregnancy. Some studies have suggested a chance for birth defects."
    ),
    "pregnancy_excerpt": (
        "Some studies have suggested a chance for birth defects with "
        "sulfamethoxazole-trimethoprim."
    ),
    "pregnancy_severity": "moderate",
    "generic_name": "Sulfamethoxazole / Trimethoprim (Bactrim® / Septra®)",
    "reference_url": (
        "https://mothertobaby.org/fact-sheets/"
        "sulfamethoxazoletrimethoprim-bactrim-septra-pregnancy/"
    ),
    "database_url": (
        "https://mothertobaby.org/fact-sheets/"
        "sulfamethoxazoletrimethoprim-bactrim-septra-pregnancy/"
    ),
}

LISINOPRIL_MTB = {
    "found": True,
    "pregnancy_summary": (
        "ACE inhibitors like lisinopril can cause serious problems for the "
        "developing baby when used in the second and third trimesters. "
        "They should not be used during pregnancy."
    ),
    "pregnancy_excerpt": (
        "ACE inhibitors should not be used during pregnancy."
    ),
    "pregnancy_severity": "high",
    "generic_name": "Lisinopril",
    "reference_url": "https://mothertobaby.org/fact-sheets/lisinopril/",
    "database_url": "https://mothertobaby.org/fact-sheets/lisinopril/",
}

# Soft first-trimester FAQ only (no after-T1 / amniotic section).
LISINOPRIL_MTB_SOFT_ONLY = {
    "found": True,
    "pregnancy_summary": (
        "It's not known if lisinopril increases the chance of birth defects "
        "when taken during the first trimester of pregnancy."
    ),
    "pregnancy_excerpt": (
        "It's not known if lisinopril increases the chance of birth defects "
        "when taken during the first trimester of pregnancy."
    ),
    "pregnancy_severity": "moderate",
    "generic_name": "Lisinopril",
    "reference_url": "https://mothertobaby.org/fact-sheets/lisinopril/",
    "database_url": "https://mothertobaby.org/fact-sheets/lisinopril/",
}

# Soft FAQ opener + strong after-T1 / amniotic-fluid warning
# (mirrors real MotherToBaby ACEI sheet structure).
LISINOPRIL_MTB_SOFT_OPENER = {
    "found": True,
    "pregnancy_summary": (
        "It's not known if lisinopril increases the chance of birth defects "
        "when taken during the first trimester of pregnancy. "
        "When used after the first trimester, ACE inhibitors such as lisinopril "
        "can cause low levels of amniotic fluid. This can lead to poor lung "
        "development and kidney problems, and can cause fetal death. "
        "Talk with your healthcare provider right away if you are pregnant "
        "and taking any ACE inhibitor, including lisinopril."
    ),
    "pregnancy_excerpt": (
        "It's not known if lisinopril increases the chance of birth defects "
        "when taken during the first trimester of pregnancy."
    ),
    "pregnancy_severity": "high",
    "generic_name": "Lisinopril",
    "reference_url": "https://mothertobaby.org/fact-sheets/lisinopril/",
    "database_url": "https://mothertobaby.org/fact-sheets/lisinopril/",
}

LISINOPRIL_MEDLINEPLUS = {
    "found": True,
    "title": "Lisinopril",
    "document_title": "Lisinopril",
    # Connect feed is often indication-only; pregnancy comes from the drug page.
    "summary_excerpt": (
        "Lisinopril is used alone or in combination with other medications to "
        "treat high blood pressure in adults and children."
    ),
    "pregnancy_summary": (
        "Do not take lisinopril if you are pregnant. If you become pregnant "
        "while taking lisinopril, call your doctor immediately. "
        "Lisinopril may harm the fetus."
    ),
    "pregnancy_excerpt": (
        "Do not take lisinopril if you are pregnant. If you become pregnant "
        "while taking lisinopril, call your doctor immediately. "
        "Lisinopril may harm the fetus."
    ),
    "reference_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
    "database_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
}

LISINOPRIL_DAILYMED = {
    "excerpt": (
        "WARNING: FETAL TOXICITY When pregnancy is detected, discontinue "
        "lisinopril as soon as possible. Drugs that act directly on the "
        "renin-angiotensin system can cause injury and death to the "
        "developing fetus."
    ),
    "reference_url": (
        "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=lisinopril"
    ),
    "setid": "lisinopril",
    "text": (
        "WARNING: FETAL TOXICITY When pregnancy is detected, discontinue "
        "lisinopril as soon as possible. Drugs that act directly on the "
        "renin-angiotensin system can cause injury and death to the "
        "developing fetus."
    ),
    "ingredient": "lisinopril",
}

BACTRIM_MEDLINEPLUS = {
    "found": True,
    "title": "Sulfamethoxazole and Trimethoprim",
    "document_title": "Sulfamethoxazole and Trimethoprim",
    "summary_excerpt": (
        "Sulfamethoxazole and trimethoprim are used to treat certain bacterial "
        "infections."
    ),
    "pregnancy_summary": (
        "Tell your doctor if you are pregnant, plan to become pregnant, or are "
        "breastfeeding. Sulfamethoxazole and trimethoprim may harm the fetus."
    ),
    "pregnancy_excerpt": (
        "Tell your doctor if you are pregnant, plan to become pregnant, or are "
        "breastfeeding. Sulfamethoxazole and trimethoprim may harm the fetus."
    ),
    "reference_url": "https://medlineplus.gov/druginfo/meds/a684026.html",
    "database_url": "https://medlineplus.gov/druginfo/meds/a684026.html",
}

MEDLINEPLUS_NO_PREGNANCY_CUES = {
    "found": True,
    "title": "Penicillin V Potassium",
    "document_title": "Penicillin V Potassium",
    "summary_excerpt": (
        "Penicillin V potassium is used to treat certain infections caused by "
        "bacteria such as pneumonia and other respiratory tract infections."
    ),
    "reference_url": "https://medlineplus.gov/druginfo/meds/a685015.html",
    "database_url": "https://medlineplus.gov/druginfo/meds/a685015.html",
}



def test_bactrim_label_text_sets_pregnancy_risk_signal():
    signals = extract_label_signals(BACTRIM_PREGNANCY_LABEL)
    assert signals["pregnancy_risk"] is True
    assert signals["signal_sections"]["pregnancy_risk"] in {
        "contraindications",
        "warnings",
    }


def test_pen_v_label_without_pregnancy_language_does_not_set_pregnancy_risk():
    signals = extract_label_signals(PEN_V_LABEL_NO_PREGNANCY)
    assert signals["pregnancy_risk"] is False


def test_mothertobaby_fact_sheet_indicates_pregnancy_concern():
    assert mothertobaby_indicates_pregnancy_concern(BACTRIM_MTB) is True
    assert mothertobaby_indicates_pregnancy_concern(LISINOPRIL_MTB) is True
    assert mothertobaby_indicates_pregnancy_concern(
        {
            "found": True,
            "pregnancy_severity": "low",
            "pregnancy_summary": "This medicine is unlikely to increase risks in pregnancy.",
        }
    ) is False
    assert mothertobaby_indicates_pregnancy_concern(None) is False


def test_medlineplus_pregnancy_cues_required_for_concern():
    assert medlineplus_indicates_pregnancy_concern(BACTRIM_MEDLINEPLUS) is True
    assert medlineplus_indicates_pregnancy_concern(LISINOPRIL_MEDLINEPLUS) is True
    assert medlineplus_indicates_pregnancy_concern(MEDLINEPLUS_NO_PREGNANCY_CUES) is False
    assert medlineplus_indicates_pregnancy_concern(None) is False
    # Connect indication-only summary must not suppress page pregnancy text.
    assert medlineplus_indicates_pregnancy_concern(
        {
            "found": True,
            "title": "Lisinopril",
            "summary_excerpt": "Lisinopril treats high blood pressure.",
            "pregnancy_excerpt": (
                "Do not take lisinopril if you are pregnant. "
                "Lisinopril may harm the fetus."
            ),
            "reference_url": "https://medlineplus.gov/druginfo/meds/a692051.html",
        }
    ) is True
    assert medlineplus_indicates_pregnancy_concern(
        {
            "found": True,
            "title": "Pain Relievers",
            "summary_excerpt": "Pain relievers are medicines that reduce pain.",
            "reference_url": "https://medlineplus.gov/painrelievers.html",
        }
    ) is False


def test_pregnant_bactrim_adaptive_fires_pregnancy_contraindication():
    label_cache = {
        "sulfamethoxazole/trimethoprim (bactrim)": BACTRIM_PREGNANCY_LABEL,
        "sulfamethoxazole and trimethoprim ds": BACTRIM_PREGNANCY_LABEL,
        "penicillin v potassium": PEN_V_LABEL_NO_PREGNANCY,
    }
    result = evaluate_adaptive_intake(
        medications=[
            "Penicillin V Potassium",
            "Sulfamethoxazole/Trimethoprim (Bactrim)",
        ],
        age=40,
        sex="female",
        pregnant=True,
        allergies=["Penicillin"],
        label_sections_cache=label_cache,
        dose_documents={},
        fetch_remote=False,
    )
    assert any(
        t["type"] == "pregnancy_contraindication"
        and "sulfamethoxazole" in (t.get("medication") or "").lower()
        for t in result["triggers"]
    )
    assert any(
        t["type"] == "severe_allergy_conflict"
        and "penicillin" in (t.get("medication") or "").lower()
        for t in result["triggers"]
    )
    # Sulfa chip not selected → no sulfa allergy interview on Bactrim.
    bactrim_triggers = [
        t["type"]
        for t in result["triggers"]
        if "sulfamethoxazole" in (t.get("medication") or "").lower()
    ]
    assert "severe_allergy_conflict" not in bactrim_triggers
    assert "pregnancy_contraindication" in bactrim_triggers


def test_mtb_alone_sets_adaptive_pregnancy_followups_when_dailymed_weak():
    """MotherToBaby concern alone is enough — DailyMed phrases not required."""
    label_cache = {
        "sulfamethoxazole/trimethoprim (bactrim)": WEAK_LABEL_NO_PREGNANCY_PHRASES,
        "lisinopril": WEAK_LABEL_NO_PREGNANCY_PHRASES,
    }
    mtb_cache = {
        "sulfamethoxazole/trimethoprim (bactrim)": BACTRIM_MTB,
        "lisinopril": LISINOPRIL_MTB,
    }
    result = evaluate_adaptive_intake(
        medications=["Sulfamethoxazole/Trimethoprim (Bactrim)", "Lisinopril"],
        age=32,
        sex="female",
        pregnant=True,
        label_sections_cache=label_cache,
        mothertobaby_cache=mtb_cache,
        dose_documents={},
        fetch_remote=False,
    )
    pregnancy_meds = {
        (t.get("medication") or "").lower()
        for t in result["triggers"]
        if t["type"] == "pregnancy_contraindication"
    }
    assert any("sulfamethoxazole" in m or "bactrim" in m for m in pregnancy_meds)
    assert any("lisinopril" in m for m in pregnancy_meds)

    # Provenance cites MotherToBaby as supporting_validation.
    bactrim_block = next(
        block
        for block in result["follow_ups"]
        if "sulfamethoxazole" in (block.get("medication") or "").lower()
        or "bactrim" in (block.get("medication") or "").lower()
    )
    prov = bactrim_block["questions"][0]["provenance"]
    mtb_ref = prov.get("mothertobaby_ref") or {}
    assert mtb_ref.get("source") == "MotherToBaby"
    assert mtb_ref.get("role") == "supporting_validation"
    assert "mothertobaby.org" in (mtb_ref.get("url") or "")

    knowledge = {
        (k.get("medication") or "").lower(): k for k in result["knowledge"]
    }
    bactrim_knowledge = next(
        v for k, v in knowledge.items() if "sulfamethoxazole" in k or "bactrim" in k
    )
    assert bactrim_knowledge["signals"]["pregnancy_risk"] is True
    assert "mothertobaby" in (
        bactrim_knowledge["signals"].get("pregnancy_risk_sources") or []
    )


def test_dailymed_alone_still_fires_pregnancy_without_mtb():
    label_cache = {
        "sulfamethoxazole/trimethoprim (bactrim)": BACTRIM_PREGNANCY_LABEL,
    }
    result = evaluate_adaptive_intake(
        medications=["Sulfamethoxazole/Trimethoprim (Bactrim)"],
        age=40,
        sex="female",
        pregnant=True,
        label_sections_cache=label_cache,
        mothertobaby_cache={},
        dose_documents={},
        fetch_remote=False,
    )
    assert any(t["type"] == "pregnancy_contraindication" for t in result["triggers"])
    knowledge = result["knowledge"][0]
    assert knowledge["signals"]["pregnancy_risk"] is True
    assert knowledge["signals"].get("pregnancy_risk_sources") == ["dailymed"]
    # No MTB contribution → no mothertobaby_ref on provenance.
    med_block = next(b for b in result["follow_ups"] if b.get("medication"))
    assert med_block["questions"][0]["provenance"].get("mothertobaby_ref") in (
        None,
        {},
    )


def test_neither_source_does_not_fire_pregnancy_trigger():
    label_cache = {
        "penicillin v potassium": PEN_V_LABEL_NO_PREGNANCY,
    }
    result = evaluate_adaptive_intake(
        medications=["Penicillin V Potassium"],
        age=40,
        sex="female",
        pregnant=True,
        label_sections_cache=label_cache,
        mothertobaby_cache={},
        medlineplus_cache={
            "penicillin v potassium": MEDLINEPLUS_NO_PREGNANCY_CUES,
            "Penicillin V Potassium": MEDLINEPLUS_NO_PREGNANCY_CUES,
        },
        dose_documents={},
        fetch_remote=False,
    )
    assert not any(
        t["type"] == "pregnancy_contraindication" for t in result["triggers"]
    )


def test_medlineplus_alone_sets_adaptive_pregnancy_followups():
    """MedlinePlus pregnancy cues alone are enough — DM / MTB not required."""
    label_cache = {
        "sulfamethoxazole/trimethoprim (bactrim)": WEAK_LABEL_NO_PREGNANCY_PHRASES,
    }
    result = evaluate_adaptive_intake(
        medications=["Sulfamethoxazole/Trimethoprim (Bactrim)"],
        age=32,
        sex="female",
        pregnant=True,
        label_sections_cache=label_cache,
        mothertobaby_cache={},
        medlineplus_cache={
            "sulfamethoxazole/trimethoprim (bactrim)": BACTRIM_MEDLINEPLUS,
            "Sulfamethoxazole/Trimethoprim (Bactrim)": BACTRIM_MEDLINEPLUS,
        },
        dose_documents={},
        fetch_remote=False,
    )
    assert any(t["type"] == "pregnancy_contraindication" for t in result["triggers"])
    knowledge = result["knowledge"][0]
    assert knowledge["signals"]["pregnancy_risk"] is True
    assert "medlineplus" in (
        knowledge["signals"].get("pregnancy_risk_sources") or []
    )


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=BACTRIM_MTB,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=None,
)
def test_pregnant_bactrim_emits_pregnancy_finding_with_sources(_mp, _mtb, _rag):
    patient = {"pregnant": True, "sex": "female", "age": 40}
    meds = [
        _med("Sulfamethoxazole/Trimethoprim (Bactrim)", "sulfamethoxazole / trimethoprim")
    ]
    # Combo products often carry both ingredients under related.IN.
    meds[0]["related"] = {"IN": ["sulfamethoxazole", "trimethoprim"]}
    meds[0]["ingredients"] = ["sulfamethoxazole", "trimethoprim"]

    report = build_reproductive_safety_report(meds, patient)
    assert report["pregnancy_dose_finding_count"] >= 1
    finding = report["findings"][0]
    assert finding.get("match_type") == "mothertobaby_record"
    assert finding.get("source") == "MotherToBaby"
    assert finding.get("reference_url")
    assert "mothertobaby.org" in (finding.get("reference_url") or "")
    evidence_sources = {
        (item.get("source") if isinstance(item, dict) else None)
        for item in (finding.get("evidence") or [])
    }
    # DailyMed should be attached as supporting label evidence when resolvable.
    assert any(
        src and ("mothertobaby" in src.lower() or "dailymed" in src.lower() or "fda" in src.lower())
        for src in evidence_sources
        if src
    )


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value={
        "source": "Guideline evidence",
        "reference_url": "https://example.com/rag",
        "excerpt": "Some pregnancy language from RAG.",
    },
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=BACTRIM_MTB,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=None,
)
def test_mtb_preferred_over_rag_when_both_available(_mp, _mtb, _rag):
    patient = {"pregnant": True, "sex": "female", "age": 40}
    report = build_reproductive_safety_report(
        [_med("Bactrim DS", "sulfamethoxazole / trimethoprim")],
        patient,
    )
    assert report["findings"]
    assert report["findings"][0].get("match_type") == "mothertobaby_record"
    assert report["findings"][0].get("source") == "MotherToBaby"


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=LISINOPRIL_MTB,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=None,
)
def test_pregnant_lisinopril_mtb_finding(_mp, _mtb, _rag):
    patient = {"pregnant": True, "sex": "female", "age": 32}
    report = build_reproductive_safety_report([_med("Lisinopril", "lisinopril")], patient)
    assert report["pregnancy_dose_finding_count"] >= 1
    finding = report["findings"][0]
    assert finding.get("match_type") == "mothertobaby_record"
    assert finding.get("source") == "MotherToBaby"
    assert "lisinopril" in (finding.get("reference_url") or "").lower() or (
        "mothertobaby.org" in (finding.get("reference_url") or "")
    )


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=None,
)
@patch("backend.services.evidence.dailymed.fetch_label_sections")
@patch("backend.dose_rule_db.resolve_dose_document")
def test_pregnant_bactrim_dailymed_fallback_when_mtb_missing(
    mock_resolve,
    mock_fetch_sections,
    _mp,
    _mtb,
    _rag,
):
    mock_resolve.return_value = (
        "sulfamethoxazole",
        {
            "setid": "f0e73842-6002-43c2-97fc-0cadc1bf6346",
            "reference_url": (
                "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?"
                "setid=f0e73842-6002-43c2-97fc-0cadc1bf6346"
            ),
            "label_sections": {},
        },
    )
    mock_fetch_sections.return_value = BACTRIM_PREGNANCY_LABEL

    patient = {"pregnant": True, "sex": "female", "age": 40}
    meds = [_med("Bactrim DS", "sulfamethoxazole / trimethoprim")]
    report = build_reproductive_safety_report(meds, patient)
    assert report["pregnancy_dose_finding_count"] >= 1
    finding = report["findings"][0]
    assert finding.get("match_type") == "dailymed_pregnancy"
    assert finding.get("reference_url")
    assert any(
        token in (finding.get("recommendation") or "").lower()
        for token in ("pregnan", "embryofetal", "kernicterus", "fetus")
    )
    evidence_urls = []
    for item in finding.get("evidence") or []:
        if isinstance(item, dict):
            evidence_urls.append(item.get("reference_url") or "")
            evidence_urls.append(item.get("source") or "")
    blob = " ".join(evidence_urls).lower()
    assert "dailymed" in blob or "fda" in blob
    # Patient-facing primary is DailyMed when it provided the label excerpt.
    assert finding.get("source") == "FDA DailyMed"
    assert finding.get("match_type") == "dailymed_pregnancy"


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=BACTRIM_MEDLINEPLUS,
)
def test_medlineplus_alone_emits_pregnancy_finding(_mp, _dm, _mtb, _rag):
    patient = {"pregnant": True, "sex": "female", "age": 32}
    report = build_reproductive_safety_report(
        [_med("Bactrim DS", "sulfamethoxazole / trimethoprim")],
        patient,
    )
    assert report["pregnancy_dose_finding_count"] >= 1
    finding = report["findings"][0]
    assert finding.get("match_type") == "medlineplus_pregnancy"
    assert finding.get("source") == "MedlinePlus"
    assert finding.get("evidence_source") == "MedlinePlus"
    assert finding.get("evidence_domain") == "Reproductive Safety"
    assert "medlineplus.gov" in (finding.get("reference_url") or "")
    assert finding.get("medlineplus_status") == "supports"


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=MEDLINEPLUS_NO_PREGNANCY_CUES,
)
def test_medlineplus_without_pregnancy_cues_does_not_emit(_mp, _dm, _mtb, _rag):
    patient = {"pregnant": True, "sex": "female", "age": 40}
    report = build_reproductive_safety_report(
        [_med("Penicillin V Potassium", "penicillin v")],
        patient,
    )
    assert report["findings"] == []


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=BACTRIM_MTB,
)
@patch("backend.services.evidence.dailymed.fetch_label_sections")
@patch("backend.dose_rule_db.resolve_dose_document")
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=BACTRIM_MEDLINEPLUS,
)
def test_multiple_sources_attach_all_evidence(
    _mp,
    mock_resolve,
    mock_fetch_sections,
    _mtb,
    _rag,
):
    """Two or three hits → finding with multiple evidence links; strongest leads."""
    mock_resolve.return_value = (
        "sulfamethoxazole",
        {
            "setid": "f0e73842-6002-43c2-97fc-0cadc1bf6346",
            "reference_url": (
                "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?"
                "setid=f0e73842-6002-43c2-97fc-0cadc1bf6346"
            ),
            "label_sections": BACTRIM_PREGNANCY_LABEL,
        },
    )
    mock_fetch_sections.return_value = BACTRIM_PREGNANCY_LABEL

    patient = {"pregnant": True, "sex": "female", "age": 40}
    report = build_reproductive_safety_report(
        [_med("Bactrim DS", "sulfamethoxazole / trimethoprim")],
        patient,
    )
    assert report["pregnancy_dose_finding_count"] >= 1
    finding = report["findings"][0]
    # DailyMed "contraindicated" outranks softer MTB / MedlinePlus phrasing.
    assert finding.get("match_type") == "dailymed_pregnancy"
    assert finding.get("evidence_source") in {"FDA DailyMed", "DailyMed"}
    assert finding.get("source") == "FDA DailyMed"
    rec = (finding.get("recommendation") or "").lower()
    assert "contraindicated" in rec or "embryofetal" in rec or "kernicterus" in rec
    blob = " ".join(
        str(item.get("source") or "") + " " + str(item.get("reference_url") or "")
        for item in (finding.get("evidence") or [])
        if isinstance(item, dict)
    ).lower()
    assert "mothertobaby" in blob
    assert "medlineplus" in blob
    assert "dailymed" in blob or "fda" in blob
    assert finding.get("medlineplus_status") == "supports"


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._dailymed_pregnancy_fallback",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=None,
)
def test_pregnant_pen_v_alone_without_pregnancy_sources_emits_nothing(
    _mp, _dm_text, _fallback, _mtb, _rag
):
    patient = {"pregnant": True, "sex": "female", "age": 40}
    report = build_reproductive_safety_report(
        [_med("Penicillin V Potassium", "penicillin v")],
        patient,
    )
    assert report["findings"] == []


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=LISINOPRIL_MTB_SOFT_ONLY,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=LISINOPRIL_MEDLINEPLUS,
)
def test_lisinopril_prefers_strong_medlineplus_over_soft_mtb_opener(
    _mp, _dm, _mtb, _rag
):
    """Soft MTB first-trimester FAQ must not lead when MedlinePlus is stronger."""
    patient = {"pregnant": True, "sex": "female", "age": 32}
    report = build_reproductive_safety_report([_med("Lisinopril", "lisinopril")], patient)
    assert report["pregnancy_dose_finding_count"] >= 1
    finding = report["findings"][0]
    rec = (finding.get("recommendation") or "").lower()
    assert "do not take" in rec or "may harm the fetus" in rec
    assert "not known" not in rec
    assert finding.get("match_type") == "medlineplus_pregnancy"
    assert finding.get("source") == "MedlinePlus"
    blob = " ".join(
        str(item.get("source") or "") + " " + str(item.get("reference_url") or "")
        for item in (finding.get("evidence") or [])
        if isinstance(item, dict)
    ).lower()
    assert "medlineplus" in blob
    assert "mothertobaby" in blob


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
    return_value=LISINOPRIL_MTB_SOFT_OPENER,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
    return_value=LISINOPRIL_DAILYMED,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=LISINOPRIL_MEDLINEPLUS,
)
def test_lisinopril_all_sources_strongest_leads_and_all_linked(
    _mp, _dm, _mtb, _rag
):
    patient = {"pregnant": True, "sex": "female", "age": 32}
    report = build_reproductive_safety_report([_med("Lisinopril", "lisinopril")], patient)
    finding = report["findings"][0]
    rec = (finding.get("recommendation") or "").lower()
    assert "not known" not in rec
    assert any(
        token in rec
        for token in (
            "fetal toxicity",
            "discontinue",
            "do not take",
            "may harm the fetus",
            "amniotic",
            "fetal death",
        )
    )
    blob = " ".join(
        str(item.get("source") or "") + " " + str(item.get("reference_url") or "")
        for item in (finding.get("evidence") or [])
        if isinstance(item, dict)
    ).lower()
    assert "mothertobaby" in blob
    assert "medlineplus" in blob
    assert "dailymed" in blob or "fda" in blob


@patch(
    "backend.services.clinical.reproductive_safety_detection.retrieve_reproductive_evidence",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._collect_dailymed_pregnancy_text",
    return_value=None,
)
@patch(
    "backend.services.clinical.reproductive_safety_detection._fetch_medlineplus_record",
    return_value=None,
)
def test_lisinopril_mtb_only_uses_strong_excerpt_from_summary(_mp, _dm, _rag):
    """Even with a soft pregnancy_excerpt field, prefer strong summary span."""
    from unittest.mock import patch as _patch

    with _patch(
        "backend.services.clinical.reproductive_safety_detection.fetch_mothertobaby_record",
        return_value=LISINOPRIL_MTB_SOFT_OPENER,
    ):
        patient = {"pregnant": True, "sex": "female", "age": 32}
        report = build_reproductive_safety_report([_med("Lisinopril", "lisinopril")], patient)
    finding = report["findings"][0]
    rec = (finding.get("recommendation") or "").lower()
    assert any(
        token in rec
        for token in ("amniotic", "fetal death", "after the first trimester")
    )
    # Soft opener must not be the lead sentence.
    assert not rec.startswith("it's not known")
    assert finding.get("match_type") == "mothertobaby_record"
