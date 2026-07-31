"""Static interaction knowledge — catalogs, label cues, ingredient/class sets.

No patient logic. No finding emission.
"""

from __future__ import annotations

ACE_INGREDIENTS = {
    "lisinopril", "enalapril", "ramipril", "benazepril", "captopril",
    "fosinopril", "moexipril", "perindopril", "quinapril", "trandolapril",
}

THIAZIDE_INGREDIENTS = {
    "hydrochlorothiazide", "chlorthalidone", "indapamide", "metolazone",
}

ARB_INGREDIENTS = {
    "losartan", "valsartan", "irbesartan", "candesartan", "olmesartan",
    "telmisartan", "eprosartan",
}

ANTICOAGULANT_INGREDIENTS = {
    "warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban",
}

TMP_SMX_INGREDIENTS = {"trimethoprim", "sulfamethoxazole"}

INTERACTION_KEYWORDS = [
    "interaction", "interactions", "interact",
    "drug interaction", "drug interactions",
    "concomitant", "concomitant use",
    "coadministration", "co-administration",
    "co-administered", "coadministered",
    "combined use",
    "avoid", "avoid use",
    "contraindicated", "contraindication",
    "not recommended",
    "monitor", "monitor closely", "monitoring",
    "adjust dose", "dose adjustment",
    "increased risk", "increase the risk", "risk of",
    "may increase", "may decrease", "may enhance",
    "may potentiate", "potentiate",
    "plasma concentrations", "serum concentrations",
    "auc", "cmax", "clearance", "metabolism",
    "cyp", "inhibitor", "inducer",
    "bleeding", "hemorrhage", "qt prolongation",
    "serotonin syndrome", "hypotension", "hyperkalemia",
    "hypoglycemia", "renal impairment", "toxicity",
]

NEGATIVE_INTERACTION_PHRASES = [
    "no meaningful clinically important",
    "no clinically important",
    "no significant interaction",
    "no pharmacokinetic interaction",
    "no interaction was observed",
    "did not affect",
    "did not alter",
    "no effect on",
]

LABEL_SECTION_SEVERITY = {
    "boxed_warning": "high",
    "contraindications": "high",
    "drug_interactions": "moderate",
    "warnings": "low",
}

SEVERITY_PRIORITY = {
    "high": 3,
    "moderate": 2,
    "low": 1,
    "needs_review": 0,
}
