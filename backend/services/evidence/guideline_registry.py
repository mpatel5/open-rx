"""Guideline registry — navigation URLs resolved at display time, not stored on evidence."""

from __future__ import annotations

from typing import Any

GUIDELINE_REGISTRY: dict[str, dict[str, str]] = {
    "ags_beers_2023": {
        "organization": "American Geriatrics Society",
        "title": "AGS Beers Criteria",
        "version": "2023",
        "navigationUrl": (
            "https://geriatricscareonline.org/toc/american-geriatrics-society-updated-beers-criteria/CL001"
        ),
    },
    "stopp_start": {
        "organization": "HRB National Clinical Programme for Older People",
        "title": "STOPP/START Criteria",
        "version": "2023",
        "navigationUrl": (
            "https://www.ucc.ie/en/hrb-national-clinical-programme-for-older-people/stopstart/"
        ),
    },
    "ada_soc": {
        "organization": "American Diabetes Association",
        "title": "ADA Standards of Care",
        "version": "2026",
        "navigationUrl": "https://diabetesjournals.org/care/issue/49/Supplement_1",
    },
    "ada_kdigo": {
        "organization": "ADA / KDIGO",
        "title": "Diabetes in CKD",
        "version": "2026",
        "navigationUrl": "https://diabetesjournals.org/care/issue/49/Supplement_1",
    },
    "kdigo": {
        "organization": "KDIGO",
        "title": "KDIGO Guidelines",
        "navigationUrl": "https://kdigo.org/guidelines/",
    },
    "kdoqi": {
        "organization": "National Kidney Foundation",
        "title": "KDOQI Guidelines",
        "navigationUrl": "https://www.kidney.org/professionals/guidelines",
    },
    "acc_guidelines": {
        "organization": "American College of Cardiology",
        "title": "ACC Clinical Guidelines",
        "navigationUrl": "https://www.acc.org/guidelines",
    },
    "aha_guidelines": {
        "organization": "American Heart Association",
        "title": "AHA Guidelines & Scientific Statements",
        "navigationUrl": "https://professional.heart.org/en/guidelines-and-statements",
    },
    "hfsa_guidelines": {
        "organization": "Heart Failure Society of America",
        "title": "HFSA Clinical Guidelines",
        "navigationUrl": "https://hfsa.org/clinical-guidelines",
    },
    "nla_guidelines": {
        "organization": "National Lipid Association",
        "title": "NLA Guidelines",
        "navigationUrl": "https://www.lipid.org/practicetools/guidelines",
    },
    "gina": {
        "organization": "Global Initiative for Asthma",
        "title": "GINA",
        "navigationUrl": "https://ginasthma.org/",
    },
    "gold_copd": {
        "organization": "GOLD",
        "title": "GOLD COPD Guidelines",
        "navigationUrl": "https://goldcopd.org/",
    },
    "chest": {
        "organization": "CHEST",
        "title": "CHEST Clinical Practice Guidelines",
        "navigationUrl": "https://journal.chestnet.org/guidelines",
    },
    "idsa": {
        "organization": "IDSA",
        "title": "IDSA Clinical Practice Guidelines",
        "navigationUrl": "https://www.idsociety.org/practice-guideline/",
    },
    "nccn": {
        "organization": "NCCN",
        "title": "NCCN Clinical Practice Guidelines",
        "navigationUrl": "https://www.nccn.org/guidelines/guidelines-detail",
    },
    "acog": {
        "organization": "ACOG",
        "title": "ACOG Clinical Guidance",
        "navigationUrl": "https://www.acog.org/clinical",
    },
    "aap_guidelines": {
        "organization": "American Academy of Pediatrics",
        "title": "AAP Clinical Practice Guidelines",
        "navigationUrl": (
            "https://publications.aap.org/pediatrics/pages/clinical-practice-guidelines-and-policies"
        ),
    },
    "uspstf": {
        "organization": "USPSTF",
        "title": "USPSTF Recommendations",
        "navigationUrl": "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics",
    },
    "cdc_acip": {
        "organization": "CDC ACIP",
        "title": "CDC ACIP Vaccine Recommendations",
        "navigationUrl": "https://www.cdc.gov/acip-recs/hcp/vaccine-specific/index.html",
    },
    "aasld": {
        "organization": "AASLD",
        "title": "AASLD Practice Guidelines",
        "navigationUrl": "https://www.aasld.org/practice-guidelines",
    },
    "acg": {
        "organization": "American College of Gastroenterology",
        "title": "ACG Guidelines",
        "navigationUrl": "https://gi.org/guidelines/",
    },
    "acr": {
        "organization": "American College of Rheumatology",
        "title": "ACR Guidelines",
        "navigationUrl": "https://rheumatology.org/clinical-practice-guidelines",
    },
    "aan": {
        "organization": "American Academy of Neurology",
        "title": "AAN Guidelines",
        "navigationUrl": "https://www.aan.com/guidelines",
    },
    "endocrine_society": {
        "organization": "Endocrine Society",
        "title": "Endocrine Society Clinical Practice Guidelines",
        "navigationUrl": "https://www.endocrine.org/clinical-practice-guidelines",
    },
}

_SOURCE_ID_PATTERNS: list[tuple[tuple[str, ...], str]] = [
    (("ada/kdigo", "ada kdigo"), "ada_kdigo"),
    (("beers", "ags beers"), "ags_beers_2023"),
    (("stopp/start", "stopp start", "stopp criteria", "start criteria"), "stopp_start"),
    (("ada standards", "ada soc", "american diabetes association", "standards of care"), "ada_soc"),
    (("kdigo",), "kdigo"),
    (("kdoqi", "national kidney foundation"), "kdoqi"),
    (("acc/aha", "acc aha"), "acc_guidelines"),
    (("acc", "american college of cardiology"), "acc_guidelines"),
    (("aha", "american heart association"), "aha_guidelines"),
    (("hfsa",), "hfsa_guidelines"),
    (("national lipid", "lipid association", "nla guideline"), "nla_guidelines"),
    (("gina",), "gina"),
    (("gold copd", "gold guideline", "gold report", "gold copd"), "gold_copd"),
    (("chest",), "chest"),
    (("idsa",), "idsa"),
    (("nccn",), "nccn"),
    (("acog",), "acog"),
    (("aap", "american academy of pediatrics", "pediatrics guidelines"), "aap_guidelines"),
    (("uspstf", "preventive services task force"), "uspstf"),
    (("acip", "cdc vaccine", "vaccine recommendations"), "cdc_acip"),
    (("aasld",), "aasld"),
    (("american college of gastroenterology", "gi.org"), "acg"),
    (("american college of rheumatology", "rheumatology.org"), "acr"),
    (("american academy of neurology", " aan "), "aan"),
    (("endocrine society",), "endocrine_society"),
]

AGS_BEERS_ORIGINAL_PUBLICATION_URL = "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10586187/"


def infer_source_id(*, title: str = "", organization: str = "") -> str | None:
    context = f"{title} {organization}".strip().lower()
    if not context:
        return None
    for patterns, source_id in _SOURCE_ID_PATTERNS:
        if any(pattern in context for pattern in patterns):
            return source_id
    return None


def guideline_registry_entry(source_id: str | None) -> dict[str, str] | None:
    if not source_id:
        return None
    entry = GUIDELINE_REGISTRY.get(source_id)
    return dict(entry) if entry else None


def guideline_navigation_url(
    source_id: str | None = None,
    *,
    title: str = "",
    organization: str = "",
) -> str | None:
    resolved_id = source_id or infer_source_id(title=title, organization=organization)
    entry = guideline_registry_entry(resolved_id)
    return entry.get("navigationUrl") if entry else None


def default_original_publication_url(
    *,
    source_id: str | None = None,
    title: str = "",
    organization: str = "",
) -> str | None:
    resolved_id = source_id or infer_source_id(title=title, organization=organization)
    if resolved_id == "ags_beers_2023":
        return AGS_BEERS_ORIGINAL_PUBLICATION_URL
    return None
