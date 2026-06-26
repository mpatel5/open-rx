"""
OpenRx — Quick Runner
Run this from the terminal to test the full pipeline on any PDF or image.

Usage:
    python run.py path/to/your/file.pdf
    python run.py path/to/pill_image.jpg

Output:
    Prints the full JSON metadata to the terminal.
    Also saves it as output.json in the same folder.
"""

import sys
import json
from backend.pipeline.input import extract_medications_from_file
from backend.pipeline.normalize import normalize_medications
from backend.pipeline.clinical import build_clinical_report
from backend.pipeline.cost import build_cost_report

def main():
    if len(sys.argv) < 2:
        print("Usage: python run.py <path_to_pdf_or_image>")
        print("Example: python run.py patient_meds.pdf")
        sys.exit(1)

    file_path = sys.argv[1]

    # ── Step 1: Extract medication names from file ──────────────────────────
    print(f"\n[1/2] Reading file: {file_path}")
    try:
        medication_names = extract_medications_from_file(file_path)
    except (FileNotFoundError, ValueError) as e:
        print(f"Error: {e}")
        sys.exit(1)

    if not medication_names:
        print("No medications found in the file.")
        print("Tip: Make sure the file contains lines like 'Metformin 500mg' or 'Lisinopril 10 mg'")
        sys.exit(0)

    print(f"  Found {len(medication_names)} medication(s): {medication_names}")

    # ── Step 2: Look up each medication in RxNorm ───────────────────────────
    print(f"\n[2/2] Looking up in RxNorm API...")
    result = normalize_medications(medication_names)
    clinical_report = build_clinical_report(result)
    cost_report = build_cost_report(result)
    result["clinical_report"] = clinical_report["clinical_report"]
    result["interaction_report"] = clinical_report["interaction_report"]
    result["cost_report"] = cost_report

    # ── Output ───────────────────────────────────────────────────────────────
    print("\n" + "─" * 60)
    print("RESULT JSON:")
    print("─" * 60)
    print(json.dumps(result, indent=2))

    with open("output.json", "w") as f:
        json.dump(result, f, indent=2)
    print("\nSaved to output.json")


if __name__ == "__main__":
    main()
