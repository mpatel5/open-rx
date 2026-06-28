"""
OpenRx — Quick Runner
Run this from the terminal to test the full pipeline on any PDF, image, or text file.

Usage:
    python run.py path/to/your/file.pdf
    python run.py path/to/medication_list.txt
    python run.py path/to/pill_image.jpg

Output:
    Prints the full JSON metadata to the terminal.
    Also saves it as output.json in the same folder.
"""

import json
import sys

from dotenv import load_dotenv

load_dotenv(override=True)

from backend.pipeline.clinical import build_clinical_report
from backend.pipeline.cost import build_cost_report
from backend.pipeline.costplus_loader import ensure_costplus_products
from backend.pipeline.input import process_input
from backend.pipeline.normalize import normalize_medications


def main():
    if len(sys.argv) < 2:
        print("Usage: python run.py <path_to_pdf_txt_or_image>")
        print("Example: python run.py Test/test_polypharmacy.txt")
        sys.exit(1)

    file_path = sys.argv[1]

    print(f"\n[1/4] Reading file: {file_path}")
    try:
        input_result = process_input(file_path)
    except (FileNotFoundError, ValueError) as e:
        print(f"Error: {e}")
        sys.exit(1)

    medications = input_result.get("medications", [])
    patient = input_result.get("patient", {})

    if not medications:
        print("No medications found in the file.")
        print("Tip: Make sure the file contains lines like 'Metformin 500mg' or 'Lisinopril 10 mg'")
        sys.exit(0)

    print(f"  Extraction method: {input_result.get('extraction_method')}")
    med_names = [
        m["name"] if isinstance(m, dict) else m for m in medications
    ]
    print(f"  Found {len(medications)} medication candidate(s): {med_names}")
    if patient.get("name") or patient.get("age") or patient.get("conditions"):
        print(f"  Patient context: name={patient.get('name')}, age={patient.get('age')}, "
              f"conditions={len(patient.get('conditions', []))}, "
              f"allergies={len(patient.get('allergies', []))}")

    print("\n[2/4] Looking up in RxNorm API...")
    result = normalize_medications(medications)
    result["patient"] = patient
    result["input_metadata"] = {
        "extraction_method": input_result.get("extraction_method"),
        "raw_text_length": input_result.get("raw_text_length"),
    }

    print("\n[3/4] Refreshing Cost Plus catalog if needed...")
    ensure_costplus_products()

    print("\n[4/4] Building clinical and cost reports...")
    cost_report = build_cost_report(result)
    clinical_report = build_clinical_report(result, patient=patient, cost_report=cost_report)

    # Attach all report sections to the final JSON payload.
    result["clinical_report"] = clinical_report["clinical_report"]
    result["interaction_report"] = clinical_report["interaction_report"]
    result["duplicate_therapy_report"] = clinical_report["duplicate_therapy_report"]
    result["allergy_report"] = clinical_report["allergy_report"]
    result["contraindication_report"] = clinical_report["contraindication_report"]
    result["guideline_report"] = clinical_report["guideline_report"]
    result["renal_dose_report"] = clinical_report["renal_dose_report"]
    result["dose_adjustment_report"] = clinical_report["dose_adjustment_report"]
    result["formulary_report"] = clinical_report["formulary_report"]
    result["combination_report"] = clinical_report["combination_report"]
    result["pill_burden_report"] = clinical_report["pill_burden_report"]
    result["optimization_report"] = clinical_report["optimization_report"]
    result["cost_report"] = cost_report

    print("\n" + "─" * 60)
    print("RESULT JSON:")
    print("─" * 60)
    print(json.dumps(result, indent=2))

    with open("output.json", "w") as f:
        json.dump(result, f, indent=2)
    print("\nSaved to output.json")


if __name__ == "__main__":
    main()
