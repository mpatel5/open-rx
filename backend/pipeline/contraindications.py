"""
Contraindication Rules Engine

Deterministic screening of patient context (conditions, age, allergies)
against known medication risks. These are explicit clinical rules — not
LLM-generated — so every flag is auditable and reproducible.

Rules match on:
  - patient conditions (substring match on condition text)
  - patient age thresholds
  - medication ingredients and RxNorm drug classes
"""

from backend.pipeline.allergy_conflicts import _get_ingredients, _normalize

# Each rule fires when ANY listed condition matches AND ANY ingredient/class matches.
CONTRAINDICATION_RULES = [
    {
        "rule_id": "nsaid_gerd_or_ulcer",
        "severity": "moderate",
        "condition_keywords": [
            "gerd", "gastroesophageal reflux", "reflux",
            "peptic ulcer", "ulcer", "gi bleed", "gastrointestinal bleed",
        ],
        "ingredients": ["ibuprofen", "naproxen", "ketorolac", "indomethacin", "diclofenac"],
        "drug_classes": ["nonsteroidal anti-inflammatory"],
        "reason": "NSAIDs can worsen gastroesophageal irritation and ulcer disease.",
        "recommendation": "Consider acetaminophen or GI-protective strategies; review NSAID need.",
    },
    {
        "rule_id": "nsaid_renal_impairment",
        "severity": "moderate",
        "condition_keywords": [
            "chronic kidney", "ckd", "renal impairment", "renal failure",
            "kidney disease", "nephropathy",
        ],
        "ingredients": ["ibuprofen", "naproxen", "ketorolac", "indomethacin", "diclofenac"],
        "drug_classes": ["nonsteroidal anti-inflammatory"],
        "reason": "NSAIDs can reduce renal perfusion and worsen kidney function.",
        "recommendation": "Avoid or minimize NSAIDs in renal impairment; monitor renal function.",
    },
    {
        "rule_id": "metformin_renal_impairment",
        "severity": "high",
        "condition_keywords": [
            "chronic kidney", "ckd", "renal impairment", "renal failure",
            "kidney disease", "dialysis",
        ],
        "ingredients": ["metformin"],
        "drug_classes": ["biguanide"],
        "reason": "Metformin accumulation increases lactic acidosis risk when eGFR is reduced.",
        "recommendation": "Verify eGFR and follow ADA/metformin renal dosing guidance.",
    },
    {
        "rule_id": "ace_inhibitor_pregnancy",
        "severity": "high",
        "condition_keywords": ["pregnant", "pregnancy"],
        "ingredients": ["lisinopril", "enalapril", "ramipril", "benazepril", "captopril"],
        "drug_classes": ["ace inhibitor"],
        "reason": "ACE inhibitors are contraindicated in pregnancy (fetal renal toxicity).",
        "recommendation": "Use pregnancy-safe antihypertensive alternatives.",
    },
    {
        "rule_id": "statin_active_liver_disease",
        "severity": "high",
        "condition_keywords": [
            "cirrhosis", "liver failure", "hepatitis", "active liver disease",
        ],
        "ingredients": ["simvastatin", "atorvastatin", "rosuvastatin", "pravastatin", "lovastatin"],
        "drug_classes": ["hmg-coa reductase inhibitor", "statin"],
        "reason": "Statins may worsen hepatic injury in active liver disease.",
        "recommendation": "Review lipid-lowering need and monitor LFTs closely.",
    },
    {
        "rule_id": "beta_blocker_asthma",
        "severity": "moderate",
        "condition_keywords": ["asthma", "reactive airway", "copd with asthma"],
        "ingredients": ["metoprolol", "atenolol", "propranolol", "carvedilol"],
        "drug_classes": ["beta-adrenergic blocker"],
        "reason": "Non-selective or some beta blockers may provoke bronchospasm.",
        "recommendation": "Prefer cardioselective agents or alternative rate control if needed.",
    },
    {
        "rule_id": "beers_zolpidem_elderly",
        "severity": "moderate",
        "min_age": 65,
        "ingredients": ["zolpidem", "zaleplon", "eszopiclone"],
        "drug_classes": [],
        "reason": "Beers Criteria: non-benzodiazepine hypnotics increase fall and delirium risk in older adults.",
        "recommendation": "Consider sleep hygiene or shorter-acting alternatives with fall precautions.",
    },
    {
        "rule_id": "beers_nsaid_elderly",
        "severity": "moderate",
        "min_age": 65,
        "ingredients": ["ibuprofen", "naproxen", "indomethacin", "ketorolac"],
        "drug_classes": ["nonsteroidal anti-inflammatory"],
        "reason": "Beers Criteria: chronic NSAID use increases GI bleed and renal injury risk in older adults.",
        "recommendation": "Use lowest effective dose briefly or prefer non-NSAID analgesia.",
    },
    {
        "rule_id": "af_anticoagulant_triple_antithrombotic",
        "severity": "high",
        "condition_keywords": ["atrial fibrillation", "atrial fib", "afib", "a-fib"],
        "requires_all_ingredients": ["warfarin", "aspirin", "ibuprofen"],
        "ingredients": [],
        "drug_classes": [],
        "reason": "Anticoagulant plus antiplatelet plus NSAID substantially increases major bleeding risk in AF.",
        "recommendation": "Review antithrombotic regimen and avoid chronic NSAID if possible.",
    },
    {
        "rule_id": "sulfonylurea_elderly_hypoglycemia",
        "severity": "moderate",
        "min_age": 65,
        "condition_keywords": ["diabetes", "diabetes mellitus", "type 2 diabetes"],
        "ingredients": ["glipizide", "glyburide", "glimepiride"],
        "drug_classes": ["sulfonylurea"],
        "reason": "Sulfonylureas carry elevated hypoglycemia risk in older adults.",
        "recommendation": "Consider agents with lower hypoglycemia risk when glycemic control allows.",
    },
]


def _med_classes(med: dict) -> set[str]:
    """Normalize RxClass strings for substring matching."""
    classes = med.get("related_concepts") or med.get("drug_classes") or []
    return {_normalize(item) for item in classes if item}


def _condition_hit(patient_conditions: list[str], keywords: list[str]) -> str | None:
    for condition in patient_conditions:
        condition_lower = _normalize(condition)
        for keyword in keywords:
            if keyword in condition_lower:
                return condition
    return None


def _ingredient_or_class_hit(med: dict, rule: dict) -> str | None:
    ingredients = _get_ingredients(med)
    classes = _med_classes(med)

    for ingredient in rule.get("ingredients", []):
        ingredient = _normalize(ingredient)
        if any(ingredient in item or item in ingredient for item in ingredients):
            return ingredient

    for class_name in rule.get("drug_classes", []):
        class_name = _normalize(class_name)
        if any(class_name in item for item in classes):
            return class_name

    return None


def _all_required_ingredients_present(medications: list[dict], required: list[str]) -> bool:
    """Used for multi-drug contraindication patterns (e.g. warfarin + aspirin + NSAID)."""
    present = set()
    required = {_normalize(item) for item in required}

    for med in medications:
        if med.get("status") != "found":
            continue
        present.update(_get_ingredients(med))

    return required.issubset(present)


def check_contraindications(medications: list[dict], patient: dict | None = None) -> dict:
    patient = patient or {}
    conditions = patient.get("conditions") or []
    age = patient.get("age")

    flags = []
    seen = set()

    for rule in CONTRAINDICATION_RULES:
        # Age-only rules (Beers) may not require a condition match.
        if rule.get("min_age") and (age is None or age < rule["min_age"]):
            continue

        matched_condition = _condition_hit(conditions, rule.get("condition_keywords", []))
        if rule.get("condition_keywords") and not matched_condition:
            continue

        # Multi-ingredient pattern rules apply once per regimen, not per med row.
        required_all = rule.get("requires_all_ingredients")
        if required_all:
            if not _all_required_ingredients_present(medications, required_all):
                continue

            key = (rule["rule_id"], tuple(sorted(required_all)))
            if key in seen:
                continue
            seen.add(key)

            flags.append({
                "rule_id": rule["rule_id"],
                "severity": rule["severity"],
                "matched_condition": matched_condition,
                "matched_medications": sorted(required_all),
                "reason": rule["reason"],
                "recommendation": rule["recommendation"],
                "source": "OpenRx deterministic rules",
            })
            continue

        for med in medications:
            if med.get("status") != "found":
                continue

            hit = _ingredient_or_class_hit(med, rule)
            if not hit:
                continue

            key = (rule["rule_id"], med.get("rxcui"))
            if key in seen:
                continue
            seen.add(key)

            flags.append({
                "rule_id": rule["rule_id"],
                "severity": rule["severity"],
                "medication": med.get("generic_name") or med.get("raw_name"),
                "raw_name": med.get("raw_name"),
                "rxcui": med.get("rxcui"),
                "matched_condition": matched_condition,
                "matched_trigger": hit,
                "reason": rule["reason"],
                "recommendation": rule["recommendation"],
                "source": "OpenRx deterministic rules",
            })

    severities = [item["severity"] for item in flags]
    overall = "none"
    if "high" in severities:
        overall = "high"
    elif "moderate" in severities:
        overall = "moderate"
    elif flags:
        overall = "low"

    return {
        "contraindication_count": len(flags),
        "overall_severity": overall,
        "contraindications": flags,
    }
