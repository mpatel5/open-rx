#!/usr/bin/env python3
"""Ensure guideline rules have rxclass keywords before ingredient lists are stripped."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CLASS_PATCHES = {
    "backend/data/guideline_catalog.py": [
        (
            '"rule_id": "af_oac_plus_antiplatelet_review"',
            '"requires_any_class_keywords": [\n'
            '            "vitamin k antagonist", "direct factor xa inhibitor", "direct thrombin inhibitor",\n'
            '        ],\n'
            '        "also_requires_any_class_keywords": [\n'
            '            "platelet aggregation inhibitor", "salicylate",\n'
            '        ],',
        ),
        (
            '"rule_id": "oa_nsaid_antiplatelet_review"',
            '"requires_any_class_keywords": ["nonsteroidal anti-inflammatory", "cyclooxygenase inhibitor"],\n'
            '        "also_requires_any_class_keywords": ["platelet aggregation inhibitor", "salicylate"],',
        ),
        (
            '"discouraged_class_keywords": [],\n        "severity": "moderate",\n        "reason": "ACP recommends CBT-I',
            '"discouraged_class_keywords": ["non-benzodiazepine hypnotic", "hypnotic", "benzodiazepine"],\n'
            '        "severity": "moderate",\n        "reason": "ACP recommends CBT-I',
        ),
        (
            '"rule_id": "asthma_laba_without_ics_review"',
            '"trigger_any_class_keywords": ["long-acting beta agonist", "beta-2 adrenergic agonist"],\n'
            '        "required_companion_class_keywords": ["inhaled corticosteroid"],',
        ),
    ],
    "backend/data/guideline_rules_extended.py": [
        (
            '"requires_supplement_match": true',
            '"requires_any_class_keywords": ["selective serotonin reuptake inhibitor"],\n'
            '        "also_requires_supplement_keywords": ["st john", "hypericum"],\n'
            '        "requires_supplement_match": true',
        ),
    ],
    "backend/data/stopp_start_rules.py": [
        (
            '"rule_id": "stopp_digoxin_high_dose_proxy"',
            '"discouraged_class_keywords": ["cardiac glycoside", "digitalis glycoside"],',
        ),
        (
            '"rule_id": "stopp_glibenclamide_elderly"',
            '"discouraged_class_keywords": ["sulfonylurea"],',
        ),
        (
            '"rule_id": "start_vitamin_d_osteoporosis"',
            '"required_any_class_keywords": ["vitamin d", "bisphosphonate", "calcium"],',
        ),
    ],
    "backend/data/uspstf_rules.py": [
        (
            '"requires_any_ingredients": ["aspirin"]',
            '"required_any_class_keywords": ["salicylate", "platelet aggregation inhibitor"],',
        ),
    ],
}


def patch_file(rel_path: str, patches: list[tuple[str, str]]) -> None:
    path = ROOT / rel_path
    text = path.read_text()
    for needle, insert in patches:
        if needle not in text:
            print(f"SKIP (needle not found): {rel_path} -> {needle[:40]}...")
            continue
        if insert.split("\n")[0].strip('"') in text:
            print(f"SKIP (already patched): {rel_path}")
            continue
        text = text.replace(needle, insert, 1)
    path.write_text(text)
    print(f"Patched {rel_path}")


def main() -> None:
    for rel_path, patches in CLASS_PATCHES.items():
        patch_file(rel_path, patches)


if __name__ == "__main__":
    main()
