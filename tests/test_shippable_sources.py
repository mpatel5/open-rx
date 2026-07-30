"""Shippable-source guard — licensed aggregators never ship as citations."""

from backend.services.reports.evidence_objects import (
    build_evidence_object,
    build_evidence_objects,
    dedupe_evidence_source_names,
)
from backend.services.reports.shippable_sources import (
    apply_shippable_source_guard,
    classify_evidence_source,
    guideline_type_label,
    is_public_url,
    sanitize_reference_url,
    scrub_citation_text,
)


def test_sanitize_drops_pubmed_zero_and_truncated():
    assert sanitize_reference_url("https://pubmed.ncbi.nlm.nih.gov/0") is None
    assert sanitize_reference_url("https://doi-") is None
    assert sanitize_reference_url("https://goldcopd.org/wp-") is None


def test_sanitize_rewrites_penn_fda_proxy():
    assert (
        sanitize_reference_url(
            "https://www-fda-gov.proxy.library.upenn.edu/media/167058/download"
        )
        == "https://www.fda.gov/media/167058/download"
    )
    assert sanitize_reference_url(
        "https://www-fda-gov.proxy.library.upenn.edu/drugs/drug-interactions-"
    ) is None


def test_scrub_citation_removes_clinicalkey_chrome_and_proxy_fragments():
    raw = (
        "Pitt B, et al. N Engl J Med. 1999;341:709-17 View In Article | "
        "Cross Reference (https://pubmed.ncbi.nlm.nih.gov/10471456). "
        "Available at: diabetesjournals-org.proxy.library.upenn.edu/care/issue/49."
    )
    cleaned = scrub_citation_text(raw)
    assert cleaned is not None
    assert "View In Article" not in cleaned
    assert "Cross Reference" not in cleaned
    assert "proxy.library" not in cleaned
    assert "https://pubmed.ncbi.nlm.nih.gov/10471456" in cleaned
    assert "Pitt B" in cleaned

    # Truncated ClinicalKey export often closes the Cross Reference with a quote.
    truncated = (
        'N Engl J Med. 1999;341:709-17 Cross Reference '
        '(https://pubmed.ncbi.nlm.nih.gov/10471456"'
    )
    cleaned2 = scrub_citation_text(truncated)
    assert cleaned2 is not None
    assert "Cross Reference" not in cleaned2
    assert "https://pubmed.ncbi.nlm.nih.gov/10471456" in cleaned2


def test_scrub_citation_strips_elsevier_boilerplate():
    excerpt = (
        "Statins deplete the lipid content of plaques. DRUG CLASS OVERVIEW "
        "HMG-CoA Reductase Inhibitors (Statins) Information Provided by Elsevier "
        "Drug Information (see details ("
    )
    cleaned = scrub_citation_text(excerpt)
    assert cleaned is not None
    assert "DRUG CLASS OVERVIEW" not in cleaned
    assert "Elsevier" not in cleaned
    assert "Statins deplete" in cleaned

    indication = (
        "DRUG CLASS OVERVIEW Nonsteroidal Antiinflammatory Drugs (NSAIDs) "
        "Information Provided by Elsevier Drug Information (see details ( ( "
        "rheumatoid arthritis"
    )
    cleaned_ind = scrub_citation_text(indication)
    assert cleaned_ind is not None
    assert "DRUG CLASS OVERVIEW" not in cleaned_ind
    assert "rheumatoid arthritis" in cleaned_ind


def test_public_url_detection():
    assert is_public_url("https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=abc")
    assert is_public_url("https://www.cdc.gov/something")
    assert not is_public_url("https://www.clinicalkey.com/#!/content/drug_class_overview/1")
    assert not is_public_url("https://online.lexi.com/")
    assert not is_public_url("https://pubmed.ncbi.nlm.nih.gov/0")
    # Salvageable FDA Penn-proxy links are rewritten to public fda.gov.
    assert is_public_url("https://www-fda-gov.proxy.library.upenn.edu/media/1")
    assert not is_public_url("https://other.proxy.library.upenn.edu/media/1")


def test_blocked_clinicalkey_rewritten_without_aggregator_name():
    row = apply_shippable_source_guard({
        "source": "ClinicalKey Drug Class Overview",
        "source_type": "guideline",
        "citation": "NSAID bleeding risk with anticoagulants.",
    })
    assert row is not None
    assert "clinicalkey" not in row["source"].lower()
    assert row["shippable_rewrite"] == "blocked_stripped"
    assert row.get("url") is None


def test_blocked_with_public_url_keeps_link():
    row = apply_shippable_source_guard({
        "source": "Lexicomp",
        "source_type": "monograph",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/",
        "citation": "Metformin renal dosing.",
    })
    assert row is not None
    assert "lexicomp" not in row["source"].lower()
    assert "pharmacist" not in row["source"].lower()
    assert row["source"] == "FDA DailyMed"
    assert "dailymed" in (row.get("reference_url") or "")
    assert row["shippable_rewrite"] == "blocked_to_public_url"


def test_pharmacist_curated_with_dailymed_url_rewrites_to_fda():
    row = apply_shippable_source_guard({
        "source": "Pharmacist-curated (Lexicomp-validated)",
        "source_type": "curated",
        "reference_url": "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=methotrexate",
    })
    assert row is not None
    assert row["source"] == "FDA DailyMed"
    assert "lexicomp" not in row["source"].lower()
    assert "pharmacist" not in row["source"].lower()
    assert "dailymed" in (row.get("reference_url") or "")


def test_guard_strips_proxy_url_even_on_public_source():
    row = apply_shippable_source_guard({
        "source": "FDA DailyMed",
        "source_type": "label",
        "reference_url": "https://www-fda-gov.proxy.library.upenn.edu/media/167058/download",
    })
    assert row is not None
    assert row.get("reference_url") == "https://www.fda.gov/media/167058/download"


def test_fda_source_stays_drug_label():
    assert classify_evidence_source({
        "source": "FDA DailyMed",
        "source_type": "label",
    }) == "public"
    assert guideline_type_label("FDA DailyMed", "label") == "Drug Label"


def test_bare_guideline_not_labeled_clinical_guideline():
    assert guideline_type_label("Clinical monitoring standard", "guideline") == "Monitoring standard"
    assert guideline_type_label("Some internal note", "guideline") == "Clinical reference"


def test_named_society_keeps_guideline_type():
    assert guideline_type_label("ADA Standards of Care", "guideline") == "Clinical Guideline"
    assert classify_evidence_source({"source": "KDIGO diabetes in CKD guideline"}) == "society"


def test_build_evidence_object_strips_clinicalkey():
    obj = build_evidence_object({
        "source": "ClinicalKey",
        "source_type": "guideline",
        "citation": "Class interaction summary.",
        "year": 2026,
    })
    assert obj is not None
    assert "clinicalkey" not in obj["source"].lower()
    assert obj["type"] != "Clinical Guideline" or "ClinicalKey" not in obj["source"]
    assert obj["shippable"] is True


def test_build_evidence_objects_monitoring_standard():
    objs = build_evidence_objects([{
        "source": "Clinical monitoring standard",
        "source_type": "monitoring_standard",
    }])
    assert len(objs) == 1
    assert objs[0]["type"] == "Monitoring standard"


def test_dedupe_skips_licensed_aggregators():
    names = dedupe_evidence_source_names([
        "FDA DailyMed",
        "ClinicalKey class overview",
        "Lexicomp",
        "ADA Standards of Care",
    ])
    assert names == ["FDA DailyMed", "ADA"]
