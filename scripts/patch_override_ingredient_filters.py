#!/usr/bin/env python3
"""Add agent-specific ingredient filters to override rules; bump catalog version."""

import json
from pathlib import Path

JSON_PATH = Path(__file__).resolve().parents[1] / "backend/data/guideline_override_references.json"

INGREDIENT_FILTER_BY_RULE = {
    "simvastatin_cyp3a4": ["simvastatin"],
    "geriatric_simvastatin": ["simvastatin"],
    "geriatric_zolpidem": ["zolpidem"],
    "geriatric_zaleplon": ["zaleplon"],
    "geriatric_eszopiclone": ["eszopiclone"],
    "apixaban_reduction": ["apixaban"],
    "hf_uptitrate_carvedilol": ["carvedilol"],
    "hf_uptitrate_lisinopril": ["lisinopril", "enalapril", "ramipril", "benazepril"],
    "hf_uptitrate_spironolactone": ["spironolactone", "eplerenone"],
    "hf_uptitrate_dapagliflozin": ["dapagliflozin", "empagliflozin", "sotagliflozin"],
    "af_rate_beta_blocker": ["metoprolol", "carvedilol", "bisoprolol", "atenolol"],
}


def main() -> None:
    data = json.loads(JSON_PATH.read_text())
    for rule in data.get("rules", []):
        rid = rule.get("rule_id")
        if rid in INGREDIENT_FILTER_BY_RULE:
            rule["match_resolved_ingredient_keywords"] = INGREDIENT_FILTER_BY_RULE[rid]
        if rid == "hf_uptitrate_lisinopril":
            rule["rxclass_keywords"] = ["ace inhibitor"]
    data["catalog_version"] = 5
    JSON_PATH.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Updated {len(INGREDIENT_FILTER_BY_RULE)} rules; catalog_version=5")


if __name__ == "__main__":
    main()
