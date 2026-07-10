"""
OpenRx — Quick Runner
Run this from the terminal to test the full pipeline on any PDF, image, or text file.

Usage:
    python run.py path/to/your/file.pdf
    python run.py path/to/medication_list.txt
    python run.py path/to/pill_image.jpg
    python run.py path/to/file.txt --json

Output:
    Prints separate Prescriber Report and Patient Report sections by default.
    Use --json for the full structured payload (saved to output.json).
    Use --prescriber-only or --patient-only to print a single section.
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
from backend.services.reports.formatter import (
    format_medication_safety_summary,
    format_patient_report_section,
    format_prescriber_report,
)


def main():
    args = sys.argv[1:]
    json_only = "--json" in args
    prescriber_only = "--prescriber-only" in args
    patient_only = "--patient-only" in args
    summary_view = "--summary" in args
    standard_view = "--standard" in args
    full_view = "--full" in args
    detail_level = "summary" if summary_view else "standard" if standard_view else "full"

    note_type = None
    for arg in args:
        if arg.startswith("--note="):
            note_type = arg.split("=", 1)[1]
    if "--note" in args:
        idx = args.index("--note")
        if idx + 1 < len(args):
            note_type = args[idx + 1]

    cli_flags = {"--json", "--prescriber-only", "--patient-only", "--summary", "--standard", "--full"}
    file_args = [
        arg for arg in args
        if arg not in cli_flags
        and not arg.startswith("--note")
        and arg != note_type
    ]

    if not file_args:
        print("Usage: python run.py <path_to_pdf_txt_or_image> [--json] [--prescriber-only] [--patient-only] [--summary|--standard|--full] [--note pharmacist-soap|physician-soap|patient-education]")
        print("Example: python run.py examples/demo_inputs/test_polypharmacy.txt")
        print("Example: python run.py case.pdf --note pharmacist-soap")
        sys.exit(1)

    if prescriber_only and patient_only:
        print("Error: choose only one of --prescriber-only or --patient-only.")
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
    if note_type:
        from backend.services.documentation import NOTE_RENDERERS, render_note

        if note_type not in NOTE_RENDERERS:
            print(f"Unknown note type {note_type!r}. Valid: {', '.join(sorted(NOTE_RENDERERS))}")
            sys.exit(1)
        report_text = render_note(result, note_type).rstrip()
        print(report_text)
        print("─" * 60)
        with open("output.json", "w") as f:
            json.dump(result, f, indent=2)
        print("\nSaved full JSON to output.json")
        return

    if prescriber_only:
        report_text = format_prescriber_report(result, detail_level=detail_level).rstrip()
    elif patient_only:
        report_text = format_patient_report_section(result).rstrip()
        if not report_text:
            print("No patient report available for this case.")
            sys.exit(0)
    else:
        report_text = format_medication_safety_summary(result, detail_level=detail_level).rstrip()
    print(report_text)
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
