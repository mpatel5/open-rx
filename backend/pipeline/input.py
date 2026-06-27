"""
Layer 1 — Input Processing
Accepts a PDF or image file and extracts medication names from it.

Supported formats: .pdf, .txt, .jpg, .jpeg, .png, .bmp, .tiff
"""

import os
import re
import fitz  # PyMuPDF
import pytesseract
from PIL import Image

# Hardcode Tesseract path for Windows
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


# ─── Main Entry Point ────────────────────────────────────────────────────────

def extract_medications_from_file(file_path: str) -> list[str]:
    """
    Given a file path, returns a list of medication name strings.
    This is the only function you need to call from outside this file.

    Example:
        meds = extract_medications_from_file("patient_meds.pdf")
        # → ["Metformin", "Lisinopril", "Atorvastatin"]
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    raw_text = _extract_text(file_path)
    medications = _parse_medication_names(raw_text)
    return medications


# ─── Step 1: Extract Raw Text ─────────────────────────────────────────────────

def _extract_text(file_path: str) -> str:
    """Extracts raw text from a PDF, plain-text, or image file."""
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".pdf":
        return _text_from_pdf(file_path)
    elif ext == ".txt":
        return _text_from_txt(file_path)
    elif ext in [".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"]:
        return _text_from_image(file_path)
    else:
        raise ValueError(f"Unsupported file type: {ext}. Use PDF, TXT, JPG, PNG, or TIFF.")


def _text_from_txt(file_path: str) -> str:
    """Reads plain-text medication lists."""
    with open(file_path, encoding="utf-8") as f:
        return f.read()


def _text_from_pdf(file_path: str) -> str:
    """Uses PyMuPDF to extract text from every page of a PDF."""
    doc = fitz.open(file_path)
    full_text = ""
    for page in doc:
        full_text += page.get_text()
    doc.close()
    return full_text


def _text_from_image(file_path: str) -> str:
    """Uses Tesseract OCR to extract text from an image file."""
    image = Image.open(file_path)

    # Convert to RGB if needed (Tesseract works best with RGB)
    if image.mode != "RGB":
        image = image.convert("RGB")

    text = pytesseract.image_to_string(image)
    return text


# ─── Step 2: Parse Medication Names ──────────────────────────────────────────

# Matches dosage patterns like: 500mg, 10 mg, 0.5mcg, 100 units, 2ml
DOSAGE_PATTERN = re.compile(
    r"\b\d+\.?\d*\s*(mg|mcg|ml|g|units?|tablets?|caps?|capsules?|patch)\b",
    re.IGNORECASE,
)

# Lines containing these words are likely not medication names
SKIP_KEYWORDS = [
    "patient", "name", "date", "doctor", "address", "phone",
    "dob", "age", "refill", "prescriber", "pharmacy", "npi",
    "signature", "qty", "quantity", "dispense", "directions",
    "take", "sig:", "route", "insurance", "rx#", "rx ",
]


def _parse_medication_names(text: str) -> list[str]:
    """
    Scans raw OCR text and pulls out likely medication names.

    Strategy:
    - Look for lines that contain a dosage (number + unit like mg/ml/mcg)
    - Strip the dosage and anything after it — keep just the drug name
    - Skip lines that look like labels, instructions, or patient info

    Example input line:  "Metformin HCl 500 mg twice daily"
    Example output:      "Metformin HCl"
    """
    lines = text.split("\n")
    found = []

    for line in lines:
        line = line.strip()

        # Skip blank or very short lines
        if not line or len(line) < 3:
            continue

        # Skip lines that are clearly not drug names
        if any(kw in line.lower() for kw in SKIP_KEYWORDS):
            continue

        # Only process lines that contain a dosage pattern
        if not DOSAGE_PATTERN.search(line):
            continue

        # Extract the drug name: take everything before the first dosage number
        name = re.split(r"\s+\d", line)[0].strip()

        # Remove any leftover non-letter characters
        name = re.sub(r"[^a-zA-Z\s\-]", "", name).strip()

        if name and len(name) > 2:
            found.append(name)

    # Remove duplicates while preserving order
    seen = set()
    unique = []
    for item in found:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            unique.append(item)

    return unique
