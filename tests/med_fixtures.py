"""Shared normalized medication fixtures with RxNorm drug classes for offline tests."""

from backend.services.normalization.sig_parser import parse_medication_sig

# RxClass strings resolved from RxNorm (used when live normalization is skipped in tests).
INGREDIENT_RXCLASSES: dict[str, list[str]] = {
    "acetaminophen": ["Analgesic", "Antipyretic"],
    "amiodarone": ["Antiarrhythmic Agent"],
    "amoxicillin": ["Penicillin Antibacterial"],
    "albuterol": ["Short-Acting Beta Agonist", "Beta-2 Adrenergic Agonist"],
    "apixaban": ["Direct Factor Xa Inhibitor"],
    "aspirin": ["Salicylate", "Platelet Aggregation Inhibitor"],
    "atorvastatin": ["HMG-CoA Reductase Inhibitor", "Statin"],
    "azathioprine": ["Immunosuppressant", "Antimetabolite"],
    "benazepril": ["ACE Inhibitor"],
    "bisoprolol": ["Beta-Adrenergic Blocker"],
    "bumetanide": ["Loop Diuretic"],
    "carbamazepine": ["Anticonvulsant"],
    "carvedilol": ["Beta-Adrenergic Blocker"],
    "cephalexin": ["Cephalosporin Antibacterial"],
    "citalopram": ["Selective Serotonin Reuptake Inhibitor"],
    "clopidogrel": ["Platelet Aggregation Inhibitor"],
    "codeine": ["Opioid Agonist", "Opiate"],
    "colchicine": ["Anti-Gout Agent"],
    "dapagliflozin": ["Sodium-Glucose Cotransporter 2 Inhibitor"],
    "digoxin": ["Cardiac Glycoside", "Digitalis Glycoside"],
    "diphenhydramine": ["Antihistamine", "Anticholinergic Agent"],
    "enoxaparin": ["Low Molecular Weight Heparin", "Anticoagulant"],
    "lorazepam": ["Benzodiazepine"],
    "alprazolam": ["Benzodiazepine"],
    "furosemide": ["Loop Diuretic"],
    "gabapentin": ["Gabapentinoid"],
    "gentamicin": ["Aminoglycoside Antibacterial"],
    "glipizide": ["Sulfonylurea"],
    "hydrochlorothiazide": ["Thiazide Diuretic"],
    "hydralazine": ["Vasodilator Agent"],
    "ibuprofen": ["Nonsteroidal Anti-inflammatory Drug"],
    "itraconazole": ["Azole Antifungal", "Cytochrome P450 3A4 Inhibitor"],
    "ketoconazole": ["Azole Antifungal", "Cytochrome P450 3A4 Inhibitor"],
    "lisinopril": ["ACE Inhibitor"],
    "lithium": ["Mood Stabilizer"],
    "losartan": ["Angiotensin II Receptor Antagonist"],
    "metformin": ["Biguanide"],
    "metoprolol": ["Beta-Adrenergic Blocker"],
    "naproxen": ["Nonsteroidal Anti-inflammatory Drug"],
    "omeprazole": ["Proton Pump Inhibitor"],
    "oxycodone": ["Opioid Agonist", "Opiate"],
    "rivaroxaban": ["Direct Factor Xa Inhibitor"],
    "phenytoin": ["Anticonvulsant"],
    "simvastatin": ["HMG-CoA Reductase Inhibitor", "Statin"],
    "salmeterol": ["Long-Acting Beta Agonist", "Beta-2 Adrenergic Agonist"],
    "spironolactone": ["Mineralocorticoid Receptor Antagonist", "Aldosterone Antagonist"],
    "vancomycin": ["Glycopeptide Antibacterial"],
    "warfarin": ["Vitamin K Antagonist"],
    "zolpidem": ["Non-Benzodiazepine Hypnotic", "Hypnotic"],
}


def test_med(name: str, ingredient: str, sig=None, *, extra_classes: list[str] | None = None) -> dict:
    ingredient = ingredient.strip().lower()
    classes = list(INGREDIENT_RXCLASSES.get(ingredient, []))
    if extra_classes:
        classes.extend(extra_classes)
    return {
        "status": "found",
        "raw_name": name,
        "generic_name": ingredient,
        "ingredients": [ingredient],
        "related": {"IN": [ingredient]},
        "related_concepts": classes,
        "sig": sig or parse_medication_sig(name),
    }
