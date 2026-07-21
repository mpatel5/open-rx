"""Brand → generic resolution for assistant questions.

Patients ask about "Ambien", the review talks about zolpidem. This resolves
common US brand names deterministically so the LLM is told, up front, which
generic a brand refers to and whether it is on the patient's list — instead of
claiming the drug was not found.
"""

from __future__ import annotations

import re

BRAND_TO_GENERIC = {
    # Sleep / psych
    "ambien": "zolpidem",
    "lunesta": "eszopiclone",
    "restoril": "temazepam",
    "xanax": "alprazolam",
    "ativan": "lorazepam",
    "valium": "diazepam",
    "klonopin": "clonazepam",
    "buspar": "buspirone",
    "desyrel": "trazodone",
    "zoloft": "sertraline",
    "prozac": "fluoxetine",
    "lexapro": "escitalopram",
    "celexa": "citalopram",
    "cymbalta": "duloxetine",
    "effexor": "venlafaxine",
    "wellbutrin": "bupropion",
    "remeron": "mirtazapine",
    "elavil": "amitriptyline",
    "seroquel": "quetiapine",
    "abilify": "aripiprazole",
    "zyprexa": "olanzapine",
    "risperdal": "risperidone",
    # Anticoagulation / cardiac
    "coumadin": "warfarin",
    "jantoven": "warfarin",
    "eliquis": "apixaban",
    "xarelto": "rivaroxaban",
    "pradaxa": "dabigatran",
    "plavix": "clopidogrel",
    "norvasc": "amlodipine",
    "prinivil": "lisinopril",
    "zestril": "lisinopril",
    "cozaar": "losartan",
    "diovan": "valsartan",
    "benicar": "olmesartan",
    "toprol": "metoprolol",
    "lopressor": "metoprolol",
    "tenormin": "atenolol",
    "coreg": "carvedilol",
    "inderal": "propranolol",
    "cardizem": "diltiazem",
    "catapres": "clonidine",
    "lasix": "furosemide",
    "aldactone": "spironolactone",
    "microzide": "hydrochlorothiazide",
    # Lipids
    "lipitor": "atorvastatin",
    "zocor": "simvastatin",
    "crestor": "rosuvastatin",
    "pravachol": "pravastatin",
    "zetia": "ezetimibe",
    # Diabetes
    "glucophage": "metformin",
    "glucotrol": "glipizide",
    "amaryl": "glimepiride",
    "januvia": "sitagliptin",
    "jardiance": "empagliflozin",
    "farxiga": "dapagliflozin",
    "invokana": "canagliflozin",
    "ozempic": "semaglutide",
    "trulicity": "dulaglutide",
    "lantus": "insulin glargine",
    "humalog": "insulin lispro",
    # GI
    "prilosec": "omeprazole",
    "nexium": "esomeprazole",
    "protonix": "pantoprazole",
    "pepcid": "famotidine",
    "zofran": "ondansetron",
    "reglan": "metoclopramide",
    # Pain / inflammation
    "tylenol": "acetaminophen",
    "advil": "ibuprofen",
    "motrin": "ibuprofen",
    "aleve": "naproxen",
    "mobic": "meloxicam",
    "celebrex": "celecoxib",
    "ultram": "tramadol",
    "neurontin": "gabapentin",
    "lyrica": "pregabalin",
    # Gout / renal / thyroid
    "zyloprim": "allopurinol",
    "aloprim": "allopurinol",
    "uloric": "febuxostat",
    "colcrys": "colchicine",
    "synthroid": "levothyroxine",
    "levoxyl": "levothyroxine",
    # Respiratory / allergy
    "ventolin": "albuterol",
    "proair": "albuterol",
    "proventil": "albuterol",
    "advair": "fluticasone salmeterol",
    "spiriva": "tiotropium",
    "singulair": "montelukast",
    "zyrtec": "cetirizine",
    "claritin": "loratadine",
    "allegra": "fexofenadine",
    "benadryl": "diphenhydramine",
    # Urology / neuro / misc
    "flomax": "tamsulosin",
    "proscar": "finasteride",
    "avodart": "dutasteride",
    "ditropan": "oxybutynin",
    "vesicare": "solifenacin",
    "aricept": "donepezil",
    "sinemet": "carbidopa-levodopa",
    "fosamax": "alendronate",
    "deltasone": "prednisone",
    "topamax": "topiramate",
    "imitrex": "sumatriptan",
}


def known_generics(context: dict) -> set[str]:
    """First-token generics from the review's medication list."""
    generics: set[str] = set()
    for med in (context.get("medications") or []):
        name = (med.get("generic_name") or med.get("raw_name") or "").strip().lower()
        if name:
            generics.add(name.split()[0])
    return generics


def terminology_notes(question: str, context: dict) -> list[str]:
    """Notes mapping brand names in the question to generics in the review."""
    generics = known_generics(context)
    notes: list[str] = []
    seen: set[str] = set()
    for token in re.findall(r"[a-z][a-z\-]+", (question or "").lower()):
        generic = BRAND_TO_GENERIC.get(token)
        if not generic or token in seen:
            continue
        seen.add(token)
        on_list = generic.split()[0] in generics
        notes.append(
            f"'{token.title()}' is a brand name for {generic}"
            + (
                ", which IS on this patient's medication list — answer about it directly."
                if on_list
                else ", which is not on this patient's medication list."
            )
        )
    return notes
