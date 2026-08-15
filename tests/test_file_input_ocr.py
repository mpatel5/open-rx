"""OCR behavior for image uploads and scanned PDFs."""

from io import BytesIO

import fitz
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.api import app
from backend.pipeline import workflow


def _image_bytes() -> bytes:
    image = Image.new("RGB", (320, 120), "white")
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def test_image_upload_reports_missing_tesseract(tmp_path, monkeypatch):
    image_path = tmp_path / "medications.png"
    image_path.write_bytes(_image_bytes())
    monkeypatch.setattr(workflow, "_tesseract", None)

    with pytest.raises(ValueError, match="Tesseract is not installed"):
        workflow._text_from_image(str(image_path))


def test_scanned_pdf_uses_ocr_fallback(tmp_path, monkeypatch):
    pdf_path = tmp_path / "scanned-medications.pdf"
    with fitz.open() as document:
        page = document.new_page(width=320, height=120)
        page.insert_image(page.rect, stream=_image_bytes())
        document.save(pdf_path)

    monkeypatch.setattr(workflow, "_tesseract", "/fake/tesseract")
    monkeypatch.setattr(
        workflow.pytesseract,
        "image_to_string",
        lambda image, config: "Metformin 500 mg twice daily",
    )

    assert "Metformin 500 mg" in workflow._text_from_pdf(str(pdf_path))


def test_ocr_prepares_small_images_for_recognition(monkeypatch):
    image = Image.new("RGB", (320, 120), "white")
    captured = {}
    monkeypatch.setattr(workflow, "_tesseract", "/fake/tesseract")

    def fake_ocr(prepared, config):
        captured["image"] = prepared
        captured["config"] = config
        return "Metformin HCIL500 mg twice daily"

    monkeypatch.setattr(workflow.pytesseract, "image_to_string", fake_ocr)

    assert "Metformin" in workflow._ocr_image(image)
    assert "HCl 500 mg" in workflow._ocr_image(image)
    assert captured["image"].mode == "L"
    assert captured["image"].width == workflow.MIN_OCR_WIDTH
    assert captured["config"] == "--psm 6"


def test_text_pdf_does_not_require_ocr(tmp_path, monkeypatch):
    pdf_path = tmp_path / "text-medications.pdf"
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Metformin 500 mg twice daily and Lisinopril 10 mg daily")
        document.save(pdf_path)

    monkeypatch.setattr(workflow, "_tesseract", None)
    text = workflow._text_from_pdf(str(pdf_path))

    assert "Metformin 500 mg" in text


def test_medication_file_endpoint_returns_extraction_without_full_pipeline(monkeypatch):
    monkeypatch.setattr(
        "backend.api.process_input",
        lambda path: {
            "medications": [{"name": "Metformin"}],
            "patient": {},
            "extraction_method": "dosage_regex",
            "raw_text_length": 24,
        },
    )

    response = TestClient(app).post(
        "/api/extract/medications-file",
        files={"file": ("medications.png", _image_bytes(), "image/png")},
    )

    assert response.status_code == 200
    assert response.json()["result"]["medications"] == [{"name": "Metformin"}]


def test_pharmacy_profile_prescriber_rows_do_not_end_medication_list():
    profile_text = """
    CURRENT MEDICATIONS  ·  3 active  ·  2 prescribers on file
    1. WARFARIN SODIUM 5 MG TABLET
    Directions: Take 1 tablet by mouth daily
    Prescriber
    Patel, R., MD
    Cardiology
    2. ASPIRIN 81 MG TABLET, DELAYED RELEASE
    Directions: Take 1 tablet by mouth daily
    Prescriber
    Patel, R., MD
    Cardiology
    3. METFORMIN HCL 1000 MG TABLET
    Directions: Take 1 tablet by mouth twice daily
    Prescriber
    Okafor, S., MD
    Family Medicine
    """

    medications, method = workflow._extract_medications(profile_text)

    assert method == "structured_blocks"
    assert [item["name"] for item in medications] == [
        "WARFARIN SODIUM",
        "ASPIRIN",
        "METFORMIN HCL",
    ]


def test_columnar_pdf_medication_table_keeps_drug_names():
    """OpenRx demo PDFs emit Drug / Strength / Directions on separate lines."""
    pdf_text = """
    Medication List Summary
    Patient
    Mary Smith
    Current Medications
    Medication
    Strength / Form
    Directions
    Warfarin
    5 mg tablet
    Take 1 tablet by mouth once daily
    Aspirin
    81 mg tablet
    Take 1 tablet by mouth once daily
    Metformin
    500 mg tablet
    Take 1 tablet by mouth twice daily
    Additional Patient Information
    Medical Conditions
    Atrial fibrillation
    Allergies
    Penicillin - rash
    Renal Function
    eGFR: 38 mL/min/1.73 m²
    """

    medications, method = workflow._extract_medications(pdf_text)

    assert method == "columnar_table"
    names = [item["name"] for item in medications]
    assert names == ["Warfarin", "Aspirin", "Metformin"]
    assert all("mg tablet" not in name.lower() for name in names)
    assert medications[0]["raw_line"].lower().startswith("warfarin 5 mg")


def test_strength_lines_are_not_numbered_medication_entries():
    """Regression: '5 mg tablet' must not parse as numbered item 5 → 'mg tablet'."""
    text = """
    Current Medications
    Warfarin
    5 mg tablet
    Take 1 tablet by mouth once daily
    """
    medications, method = workflow._extract_medications(text)
    assert method == "columnar_table"
    assert [item["name"] for item in medications] == ["Warfarin"]


def test_one_line_medication_section_not_swallowed_by_columnar():
    """Single-line meds (drug + dose) must use medication_section, not columnar glue."""
    text = """
    Medications
    Warfarin 5 mg daily
    TMP-SMX DS BID x7 days
    Diazepam 5 mg nightly
    Lisinopril 20 mg daily
    """
    medications, method = workflow._extract_medications(text)
    assert method == "medication_section"
    raw = [item.get("raw_line") or item.get("name") for item in medications]
    assert any("Warfarin" in line for line in raw)
    assert any("TMP-SMX" in line for line in raw)
    assert any("Diazepam" in line for line in raw)
    assert len(medications) >= 4


def test_pharmacy_profile_separates_allergies_from_indications():
    profile_text = """
    ALLERGIES
    PENICILLIN — Rash (Documented 04/2019)
    INDICATIONS ON FILE
    Atrial fibrillation
    Type 2 diabetes mellitus
    CURRENT MEDICATIONS
    1. WARFARIN SODIUM 5 MG TABLET
    """

    patient = workflow.extract_patient_context(profile_text)

    assert patient["allergies"] == ["PENICILLIN — Rash (Documented 04/2019)"]
    assert patient["conditions"] == ["Atrial fibrillation", "Type 2 diabetes mellitus"]
