#!/usr/bin/env python3
"""
Quick demo of dose_adjustment_report without RxNorm API calls.

Usage:
    python scripts/demo_dose_adjustments.py examples/demo_inputs/test_hf_dosing.txt
    python scripts/demo_dose_adjustments.py examples/demo_inputs/test_pediatric_dosing.txt
    python scripts/demo_dose_adjustments.py examples/demo_inputs/test_tier_full_dosing.txt
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.dosing import build_dose_adjustment_report
from backend.pipeline.workflow import process_input


def _stub_normalize(medication_entries: list[dict]) -> list[dict]:
    """Build minimal found meds so dose rules can match ingredient names."""
    meds = []
    for entry in medication_entries:
        name = (entry.get("name") or "").strip()
        if not name:
            continue
        generic = name.lower()
        meds.append({
            "status": "found",
            "raw_name": entry.get("raw_line") or name,
            "generic_name": generic,
            "ingredients": [generic.split()[0]],
            "sig": entry.get("sig"),
        })
    return meds


def main():
    if len(sys.argv) < 2:
        print("Usage: python scripts/demo_dose_adjustments.py <medication_list.txt>")
        sys.exit(1)

    file_path = sys.argv[1]
    result = process_input(file_path)
    patient = result["patient"]
    medications = _stub_normalize(result["medications"])

    report = build_dose_adjustment_report(medications, patient)

    print(f"\nFile: {file_path}")
    print(f"Patient: age={patient.get('age')}, weight_kg={patient.get('vitals', {}).get('weight_kg')}")
    print(f"Labs: {json.dumps(patient.get('labs') or {}, indent=2)}")
    if patient.get("pharmacogenomics"):
        print(f"PGx: {patient['pharmacogenomics']}")
    print(f"\nOverall severity: {report['overall_severity']}")
    print(f"Total adjustments: {report['total_adjustment_count']}")
    catalog = report.get("label_sourced", {}).get("catalog", {})
    if catalog:
        print(
            f"Label DB: v{catalog.get('catalog_version')} — "
            f"{catalog.get('rule_count')} rules, {catalog.get('document_count')} DailyMed docs"
        )

    for section, key in [
        ("Renal", "renal"),
        ("Electrolyte", "electrolyte"),
        ("INR", "inr"),
        ("Interaction", "interaction"),
        ("Geriatric", "geriatric"),
        ("Pediatric", "pediatric"),
        ("Antibiotic/Insulin", "antibiotic_insulin"),
        ("TDM", "tdm"),
        ("Pharmacogenomics", "pharmacogenomics"),
        ("Indication titration", "indication_titration"),
    ]:
        block = report.get(key) or {}
        count = block.get("adjustment_count", 0)
        if count:
            print(f"\n── {section} ({count}) ──")
            for adj in block["adjustments"][:5]:
                med = adj.get("medication") or adj.get("rule_id") or adj.get("lab_key")
                action = adj.get("action")
                how = (adj.get("how_to_adjust") or "")[:120]
                print(f"  • {med}: {action} — {how}...")
            if count > 5:
                print(f"  ... and {count - 5} more")

    out_path = Path(file_path).with_suffix(".dose_report.json")
    with open(out_path, "w") as f:
        json.dump({"patient": patient, "dose_adjustment_report": report}, f, indent=2)
    print(f"\nFull JSON saved to {out_path}")


if __name__ == "__main__":
    main()
