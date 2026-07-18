"""Citation metadata for OpenRx clinical calculation formulas.

Official guidance URLs and original publications are attached to every
structured result. Do not invent clinical interpretation beyond what each
score's definition requires.
"""

from __future__ import annotations

from typing import Any

Citation = dict[str, Any]

# ---------------------------------------------------------------------------
# Official / guidance sources (user-specified)
# ---------------------------------------------------------------------------

NKF_CKD_EPI_2021 = {
    "kind": "official",
    "title": "NKF CKD-EPI Creatinine Equation (2021)",
    "url": "https://www.kidney.org/professionals/ckd-epi-creatinine-equation-2021",
}

COCKCROFT_GAULT_PUBMED = {
    "kind": "original",
    "title": "Cockcroft DW, Gault MH. Prediction of creatinine clearance from serum creatinine. Nephron. 1976.",
    "url": "https://pubmed.ncbi.nlm.nih.gov/1244564/",
    "pmid": "1244564",
}

CRCL_OVERVIEW_NCBI = {
    "kind": "official",
    "title": "Creatinine Clearance — StatPearls",
    "url": "https://www.ncbi.nlm.nih.gov/books/NBK544228/",
}

BSA_WIKIPEDIA = {
    "kind": "reference",
    "title": "Body surface area (Mosteller)",
    "url": "https://en.wikipedia.org/wiki/Body_surface_area",
}

MOSTELLER_NEJM = {
    "kind": "original",
    "title": "Mosteller RD. Simplified calculation of body-surface area. N Engl J Med. 1987.",
    "url": "https://doi.org/10.1056/NEJM198710223171717",
    "doi": "10.1056/NEJM198710223171717",
}

CDC_BMI = {
    "kind": "official",
    "title": "CDC Adult BMI Calculator",
    "url": "https://www.cdc.gov/bmi/adult-calculator/index.html",
}

FDA_RENAL_PK_ABSOLUTE_EGFR = {
    "kind": "official",
    "title": "FDA renal pharmacokinetics guidance — absolute (non–BSA-normalized) GFR for dosing context",
    "url": "https://www.fda.gov/drugs/news-events-human-drugs/updating-fdas-approach-evaluating-impact-kidney-function-pharmacokinetics",
    "note": "Absolute eGFR ≈ indexed eGFR × (BSA / 1.73 m²).",
}

ANION_GAP_NCBI = {
    "kind": "official",
    "title": "Anion Gap — StatPearls",
    "url": "https://www.ncbi.nlm.nih.gov/books/NBK539757/",
}

CORRECTED_SODIUM_NCBI = {
    "kind": "official",
    "title": "Hypernatremia / corrected sodium in hyperglycemia — StatPearls",
    "url": "https://www.ncbi.nlm.nih.gov/books/NBK482142/",
}

OSMOLALITY_NCBI = {
    "kind": "official",
    "title": "Serum Osmolality and Osmolar Gap — StatPearls",
    "url": "https://www.ncbi.nlm.nih.gov/books/NBK567764/",
}

ANC_CTEP = {
    "kind": "official",
    "title": "NCI CTEP / CTCAE — Absolute Neutrophil Count",
    "url": "https://ctep.cancer.gov/protocoldevelopment/electronic_applications/ctc.htm",
}

CHILD_PUGH_NCBI = {
    "kind": "official",
    "title": "Child-Pugh Classification — StatPearls",
    "url": "https://www.ncbi.nlm.nih.gov/books/NBK542308/",
}

MELD_OPTN = {
    "kind": "official",
    "title": "OPTN / HRSA — MELD score for liver allocation",
    "url": "https://optn.transplant.hrsa.gov/",
}

R_RATIO_NCBI = {
    "kind": "official",
    "title": "Drug-Induced Liver Injury (R ratio) — StatPearls",
    "url": "https://www.ncbi.nlm.nih.gov/books/NBK548733/",
}

CORRECTED_CALCIUM_PUBMED = {
    "kind": "original",
    "title": "Albumin-corrected calcium — clinical context (Payne-type correction).",
    "url": "https://pubmed.ncbi.nlm.nih.gov/37076097/",
    "pmid": "37076097",
}

# ---------------------------------------------------------------------------
# Original publications (module docs / result citations)
# ---------------------------------------------------------------------------

INKER_CKD_EPI_2021 = {
    "kind": "original",
    "title": "Inker LA et al. New Creatinine- and Cystatin C–Based Equations to Estimate GFR without Race. N Engl J Med. 2021.",
    "url": "https://www.nejm.org/doi/full/10.1056/NEJMoa2102953",
    "doi": "10.1056/NEJMoa2102953",
}

PUGH_1973 = {
    "kind": "original",
    "title": "Pugh RNH et al. Transection of the oesophagus for bleeding oesophageal varices. Br J Surg. 1973.",
    "url": "https://pubmed.ncbi.nlm.nih.gov/4541913/",
    "pmid": "4541913",
}

FORMULA_CITATIONS: dict[str, list[Citation]] = {
    "ckd_epi_2021_egfr": [NKF_CKD_EPI_2021, INKER_CKD_EPI_2021],
    "cockcroft_gault_crcl": [COCKCROFT_GAULT_PUBMED, CRCL_OVERVIEW_NCBI],
    "bsa_mosteller": [BSA_WIKIPEDIA, MOSTELLER_NEJM],
    "bmi": [CDC_BMI],
    "absolute_egfr": [FDA_RENAL_PK_ABSOLUTE_EGFR, NKF_CKD_EPI_2021],
    "anion_gap": [ANION_GAP_NCBI],
    "corrected_sodium": [CORRECTED_SODIUM_NCBI],
    "serum_osmolality": [OSMOLALITY_NCBI],
    "anc": [ANC_CTEP],
    "child_pugh": [CHILD_PUGH_NCBI, PUGH_1973],
    "meld": [MELD_OPTN],
    "r_ratio": [R_RATIO_NCBI],
    "corrected_calcium": [CORRECTED_CALCIUM_PUBMED],
}


def citations_for(formula_id: str) -> list[Citation]:
    return [dict(c) for c in FORMULA_CITATIONS.get(formula_id, [])]
