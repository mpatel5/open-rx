import io
import time
from typing import Optional

import requests
from bs4 import BeautifulSoup
import pdfplumber

SOURCES = [
    {
        "url": "https://www.nccih.nih.gov/health/providers/clinicalpractice",
        "title": "NCCIH Clinical Practice Guidelines Index",
        "category": "Integrative",
        "guideline_id": "nccih_integrative",
    },
    {
        "url": "https://www.heart.org/en/health-topics/atrial-fibrillation/treatment-and-prevention-of-atrial-fibrillation",
        "title": "AHA Atrial Fibrillation Treatment Overview",
        "category": "Cardiology",
        "guideline_id": "acc_aha_af_2023",
    },
    {
        "url": "https://www.heart.org/en/health-topics/heart-failure/treatment-options-for-heart-failure",
        "title": "AHA Heart Failure Treatment Overview",
        "category": "Cardiology",
        "guideline_id": "aha_acc_hfsa_hf_2022",
    },
    {
        "url": "https://www.nhlbi.nih.gov/health/high-blood-pressure/treatment",
        "title": "NHLBI Hypertension Treatment",
        "category": "Cardiology",
        "guideline_id": "acc_aha_hypertension_2017",
    },
    {
        "url": "https://www.niddk.nih.gov/health-information/diabetes/overview/insulin-medicines-treatments",
        "title": "NIDDK Diabetes Medicines",
        "category": "Endocrinology",
        "guideline_id": "niddk_diabetes_medicines",
    },
    {
        "url": "https://www.niddk.nih.gov/health-information/kidney-disease/chronic-kidney-disease-ckd/prevention",
        "title": "NIDDK Chronic Kidney Disease Prevention and Treatment",
        "category": "Nephrology",
        "guideline_id": "ada_kdigo_diabetes_ckd",
    },
    {
        "url": "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics/uspstf-a-and-b-recommendations",
        "title": "USPSTF A/B Recommendations",
        "category": "Preventive",
        "guideline_id": "uspstf_ab_recommendations",
    },
    {
        "url": "https://www.cdc.gov/antibiotic-use/uti.html",
        "title": "CDC Antibiotic Use for Urinary Tract Infections",
        "category": "Infectious Disease",
        "guideline_id": "idsa_uti",
    },
    {
        "url": "https://goldcopd.org/2024-gold-report-executive-summary/",
        "title": "GOLD COPD Executive Summary",
        "category": "Pulmonology",
        "guideline_id": "gold_copd",
    },
    {
        "url": "https://ginasthma.org/2024-gina-strategy-report/",
        "title": "GINA Asthma Strategy Overview",
        "category": "Pulmonology",
        "guideline_id": "gina_asthma",
    },
]

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
}


def fetch_html(url: str) -> str:
    resp = requests.get(url, headers=_HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup.find_all(["script", "style", "nav", "header", "footer"]):
        tag.decompose()
    return soup.get_text(separator=" ", strip=True)


def fetch_pdf(url: str) -> str:
    resp = requests.get(url, headers=_HEADERS, timeout=15)
    resp.raise_for_status()
    buf = io.BytesIO(resp.content)
    pages = []
    with pdfplumber.open(buf) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                pages.append(text)
    return "\n".join(pages)


def fetch_source(source_dict: dict) -> dict:
    url = source_dict["url"]
    try:
        if url.lower().endswith(".pdf"):
            text = fetch_pdf(url)
        else:
            text = fetch_html(url)
        return {**source_dict, "raw_text": text}
    except Exception as e:
        print(f"  WARNING: failed to fetch '{source_dict['title']}': {e}")
        return {**source_dict, "raw_text": "", "error": str(e)}


def crawl_all(sources: Optional[list] = None) -> list:
    if sources is None:
        sources = SOURCES
    results = []
    for i, source in enumerate(sources):
        if i > 0:
            time.sleep(1)
        results.append(fetch_source(source))
    return results


if __name__ == "__main__":
    results = crawl_all()

    failed = [r["title"] for r in results if not r["raw_text"]]
    success_count = len(results) - len(failed)
    print(f"Fetched {success_count}/{len(results)} sources successfully. Failed: {failed}")

    aha = next((r for r in results if "Heart Failure" in r["title"]), None)
    if aha and aha["raw_text"]:
        print("\nAHA Heart Failure first 300 chars:")
        print(aha["raw_text"][:300])
