#!/usr/bin/env python3
"""Add rxclass_keywords to guideline_override_references.json; remove ingredient lists."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSON_PATH = ROOT / "backend/data/guideline_override_references.json"

RXCLASS_BY_RULE = {
    "hyperkalemia_hold_k_altering_agents": {
        "rxclass_keywords": [
            "ace inhibitor", "angiotensin ii receptor antagonist",
            "mineralocorticoid receptor antagonist", "aldosterone antagonist",
            "potassium-sparing diuretic", "potassium",
        ],
    },
    "borderline_hyperkalemia_monitor": {
        "rxclass_keywords": [
            "ace inhibitor", "angiotensin ii receptor antagonist",
            "mineralocorticoid receptor antagonist", "potassium-sparing diuretic",
        ],
    },
    "hypokalemia_diuretic_digoxin_review": {
        "rxclass_keywords": [
            "loop diuretic", "thiazide", "cardiac glycoside", "antiarrhythmic",
        ],
    },
    "hypomagnesemia_replete": {
        "rxclass_keywords": ["loop diuretic", "thiazide", "proton pump inhibitor"],
    },
    "hypercalcemia_hold": {
        "rxclass_keywords": ["calcium", "vitamin d", "thiazide"],
    },
    "hypocalcemia_bisphosphonate": {
        "rxclass_keywords": ["bisphosphonate"],
    },
    "hyperphosphatemia_binder": {
        "rxclass_keywords": ["phosphate binder"],
    },
    "hyponatremia_siadh": {
        "rxclass_keywords": [
            "selective serotonin reuptake inhibitor", "thiazide", "anticonvulsant",
        ],
    },
    "inr_critical_high": {"rxclass_keywords": ["vitamin k antagonist"]},
    "inr_above_range": {"rxclass_keywords": ["vitamin k antagonist"]},
    "inr_below_range": {"rxclass_keywords": ["vitamin k antagonist"]},
    "inr_therapeutic": {"rxclass_keywords": ["vitamin k antagonist"]},
    "warfarin_amiodarone": {
        "trigger_rxclass_keywords": ["vitamin k antagonist"],
        "interacting_rxclass_keywords": ["antiarrhythmic"],
    },
    "warfarin_diltiazem": {
        "trigger_rxclass_keywords": ["vitamin k antagonist"],
        "interacting_rxclass_keywords": ["calcium channel blocker"],
    },
    "warfarin_macrolide": {
        "trigger_rxclass_keywords": ["vitamin k antagonist"],
        "interacting_rxclass_keywords": ["macrolide"],
    },
    "simvastatin_cyp3a4": {
        "trigger_rxclass_keywords": ["hmg-coa reductase inhibitor", "statin"],
        "interacting_rxclass_keywords": ["cytochrome p450 3a4 inhibitor", "azole antifungal"],
    },
    "colchicine_pgp": {
        "trigger_rxclass_keywords": ["colchicine", "anti-gout"],
        "interacting_rxclass_keywords": ["p-glycoprotein inhibitor"],
    },
    "metoprolol_cyp2d6": {
        "trigger_rxclass_keywords": ["beta-adrenergic blocker"],
        "interacting_rxclass_keywords": ["cytochrome p450 2d6 inhibitor"],
    },
    "geriatric_digoxin": {"rxclass_keywords": ["cardiac glycoside", "digitalis glycoside"]},
    "geriatric_zolpidem": {"rxclass_keywords": ["non-benzodiazepine hypnotic", "hypnotic"]},
    "geriatric_zaleplon": {"rxclass_keywords": ["non-benzodiazepine hypnotic", "hypnotic"]},
    "geriatric_eszopiclone": {"rxclass_keywords": ["non-benzodiazepine hypnotic", "hypnotic"]},
    "geriatric_simvastatin": {"rxclass_keywords": ["hmg-coa reductase inhibitor", "statin"]},
    "geriatric_ibuprofen": {"rxclass_keywords": ["nonsteroidal anti-inflammatory"]},
    "geriatric_naproxen": {"rxclass_keywords": ["nonsteroidal anti-inflammatory"]},
    "geriatric_diphenhydramine": {"rxclass_keywords": ["antihistamine", "anticholinergic"]},
    "geriatric_amitriptyline": {"rxclass_keywords": ["tricyclic antidepressant"]},
    "pgx_cyp2d6_poor_metabolizer_codeine": {"rxclass_keywords": ["opioid", "opiate"]},
    "pgx_cyp2d6_ultrarapid_metabolizer_codeine": {"rxclass_keywords": ["opioid", "opiate"]},
    "pgx_cyp2c19_poor_metabolizer_clopidogrel": {
        "rxclass_keywords": ["platelet aggregation inhibitor"],
    },
    "pgx_cyp2c19_poor_metabolizer_citalopram": {
        "rxclass_keywords": ["selective serotonin reuptake inhibitor"],
    },
    "pgx_tpmt_low_activity_azathioprine": {"rxclass_keywords": ["immunosuppressant", "antimetabolite"]},
    "pgx_hla_b5701_positive_abacavir": {
        "rxclass_keywords": ["nucleoside reverse transcriptase inhibitor"],
    },
    "pgx_hla_b1502_positive_carbamazepine": {"rxclass_keywords": ["anticonvulsant"]},
    "apixaban_reduction": {"rxclass_keywords": ["direct factor xa inhibitor"]},
    "enoxaparin_obesity": {"rxclass_keywords": ["low molecular weight heparin"]},
    "hf_uptitrate_carvedilol": {"rxclass_keywords": ["beta-adrenergic blocker"]},
    "hf_uptitrate_lisinopril": {
        "rxclass_keywords": ["ace inhibitor", "angiotensin ii receptor antagonist"],
    },
    "hf_uptitrate_spironolactone": {
        "rxclass_keywords": ["mineralocorticoid receptor antagonist", "aldosterone antagonist"],
    },
    "hf_uptitrate_dapagliflozin": {
        "rxclass_keywords": ["sodium-glucose cotransporter 2 inhibitor"],
    },
    "af_rate_beta_blocker": {"rxclass_keywords": ["beta-adrenergic blocker"]},
    "statin_ascvd_intensify": {"rxclass_keywords": ["hmg-coa reductase inhibitor", "statin"]},
}

DROP_KEYS = (
    "medication_ingredients",
    "trigger_ingredients",
    "interacting_ingredients",
)


def main() -> None:
    data = json.loads(JSON_PATH.read_text())
    for rule in data.get("rules", []):
        rid = rule.get("rule_id")
        mapping = RXCLASS_BY_RULE.get(rid, {})
        for key, value in mapping.items():
            rule[key] = value
        if rid in RXCLASS_BY_RULE and "rxclass_keywords" not in mapping:
            pass
        elif rid not in RXCLASS_BY_RULE and rule.get("family") == "statin":
            rule.setdefault("rxclass_keywords", ["hmg-coa reductase inhibitor", "statin"])
        for drop in DROP_KEYS:
            rule.pop(drop, None)
    data["catalog_version"] = 2
    JSON_PATH.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Migrated {len(data['rules'])} rules in {JSON_PATH}")


if __name__ == "__main__":
    main()
