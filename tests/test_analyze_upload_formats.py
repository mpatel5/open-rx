"""Regression: PNG / JPEG / PDF uploads through POST /api/analyze."""

from __future__ import annotations

import io
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.api import app

_REPO = Path(__file__).resolve().parents[1]
_PDF_FIXTURE = _REPO / "examples" / "demo_inputs" / "test_meds.pdf"
_JPG_FIXTURE = _REPO / "examples" / "demo_inputs" / "mary_smith_medication_profile.jpg"
_PDF_MARY = _REPO / "examples" / "demo_inputs" / "mary_smith_medication_profile.pdf"


@pytest.fixture
def client(monkeypatch):
    # Isolate upload/extract assertions from flaky CostPlus network calls.
    monkeypatch.setattr(
        "backend.pipeline.orchestrator.ensure_costplus_products",
        lambda: {"refreshed": False},
    )
    return TestClient(app)


def _image_bytes(fmt: str, text: str = "Lisinopril 10 mg tablet daily") -> bytes:
    image = Image.new("RGB", (640, 160), color=(255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.text((20, 60), text, fill=(0, 0, 0))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def _corrupt_png() -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"not-a-real-png-payload"


def test_analyze_rejects_corrupt_png_with_400(client):
    response = client.post(
        "/api/analyze",
        files={"file": ("bad.png", _corrupt_png(), "image/png")},
    )
    assert response.status_code == 400
    detail = str(response.json().get("detail") or "").lower()
    assert "image" in detail or "png" in detail or "jpeg" in detail


def test_analyze_rejects_corrupt_pdf_with_400(client):
    response = client.post(
        "/api/analyze",
        files={"file": ("bad.pdf", b"%PDF-1.4 not-a-real-pdf", "application/pdf")},
    )
    assert response.status_code == 400
    detail = str(response.json().get("detail") or "").lower()
    assert "pdf" in detail


@pytest.mark.parametrize(
    ("filename", "mime", "payload"),
    [
        ("meds.png", "image/png", lambda: _image_bytes("PNG")),
        ("meds.jpg", "image/jpeg", lambda: _image_bytes("JPEG")),
        ("meds.jpeg", "image/jpeg", lambda: _image_bytes("JPEG")),
    ],
)
def test_analyze_accepts_png_and_jpeg(client, filename, mime, payload):
    response = client.post(
        "/api/analyze",
        files={"file": (filename, payload(), mime)},
    )
    # Valid images must never 500. OCR may find meds (200), find none (422),
    # but must not treat a readable image as a corrupt-file 400.
    assert response.status_code in {200, 422}, response.text
    if response.status_code == 200:
        body = response.json()
        assert body.get("ok") is True
        assert "summary" in body


def test_analyze_accepts_real_jpg_fixture(client):
    if not _JPG_FIXTURE.exists():
        pytest.skip("JPG fixture missing")
    response = client.post(
        "/api/analyze",
        files={"file": ("mary.jpg", _JPG_FIXTURE.read_bytes(), "image/jpeg")},
    )
    assert response.status_code in {200, 422}, response.text
    assert response.status_code != 500


def test_analyze_accepts_pdf_fixture(client):
    fixture = _PDF_FIXTURE if _PDF_FIXTURE.exists() else _PDF_MARY
    if not fixture.exists():
        pytest.skip("PDF fixture missing")
    response = client.post(
        "/api/analyze",
        files={"file": (fixture.name, fixture.read_bytes(), "application/pdf")},
    )
    assert response.status_code in {200, 422}, response.text
    assert response.status_code != 500
    if response.status_code == 200:
        assert response.json().get("ok") is True


def test_extract_text_pdf_roundtrip(tmp_path):
    from backend.pipeline.workflow import _extract_text

    pdf_path = tmp_path / "meds.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Metformin 500 mg twice daily")
    doc.save(pdf_path)
    doc.close()
    text = _extract_text(str(pdf_path))
    assert "Metformin" in text
