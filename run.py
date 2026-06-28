"""
OpenRx — Quick Runner
Run this from the terminal to test the full pipeline on any PDF, image, or text file.

Usage:
    python run.py path/to/your/file.pdf
    python run.py path/to/medication_list.txt
    python run.py path/to/pill_image.jpg
    python run.py path/to/file.txt --json

Output:
    Prints a clinician-readable Medication Safety Summary by default.
    Use --json for the full structured payload (saved to output.json).
"""

import json
import sys

from dotenv import load_dotenv

load_dotenv(override=True)

from backend.pipeline.orchestrator import (
    NoMedicationsFound,
    PipelineInputError,
    execute_pipeline,
)
from backend.services.reports.formatter import format_medication_safety_summary


def main():
    args = sys.argv[1:]
    json_only = "--json" in args
    file_args = [arg for arg in args if arg != "--json"]

    if not file_args:
        print("Usage: python run.py <path_to_pdf_txt_or_image> [--json]")
        print("Example: python run.py Test/test_polypharmacy.txt")
        sys.exit(1)

    file_path = file_args[0]

    print(f"\n[1/4] Reading file: {file_path}")
    try:
        result = execute_pipeline(file_path=file_path)
    except PipelineInputError as exc:
        print(f"Error: {exc}")
        sys.exit(1)
    except NoMedicationsFound:
        print("No medications found in the file.")
        print("Tip: Make sure the file contains lines like 'Metformin 500mg' or 'Lisinopril 10 mg'")
        sys.exit(0)

    input_metadata = result.get("input_metadata", {})
    patient = result.get("patient", {})
    medications = result.get("medications", [])

    print(f"  Extraction method: {input_metadata.get('extraction_method')}")
    med_names = [m.get("raw_name") or m.get("generic_name") for m in medications]
    print(f"  Found {len(medications)} medication candidate(s): {med_names}")
    if patient.get("name") or patient.get("age") or patient.get("conditions"):
        print(
            f"  Patient context: name={patient.get('name')}, age={patient.get('age')}, "
            f"conditions={len(patient.get('conditions', []))}, "
            f"allergies={len(patient.get('allergies', []))}"
        )

    print("\n[2/4] RxNorm normalization complete")
    print("\n[3/4] Cost Plus catalog ready")
    print("\n[4/4] Clinical and cost reports complete")

    print("\n" + "─" * 60)
    print(format_medication_safety_summary(result).rstrip())
    print("─" * 60)

    with open("output.json", "w") as f:
        json.dump(result, f, indent=2)
    print("\nSaved full JSON to output.json")

    if json_only:
        print("\n" + "─" * 60)
        print("RESULT JSON:")
        print("─" * 60)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
