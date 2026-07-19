"""Text extraction for acquired evidence documents (PDF text layer / plain text).

Uses PyMuPDF (already a project dependency). Does not OCR scanned pages;
callers should record ``text_extraction.ocr_needed`` when the layer is empty.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TextExtractionResult:
    text: str
    page_count: int | None
    char_count: int
    method: str
    ocr_needed: bool
    notes: str | None = None


def extract_text(path: Path | str) -> TextExtractionResult:
    """Extract text from a PDF (text layer) or UTF-8 text file."""
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix in {".txt", ".md"}:
        text = file_path.read_text(encoding="utf-8", errors="replace")
        return TextExtractionResult(
            text=text,
            page_count=None,
            char_count=len(text),
            method="plain_text",
            ocr_needed=False,
        )
    if suffix == ".pdf":
        return _extract_pdf_text_layer(file_path)
    raise ValueError(f"Unsupported evidence file type for text extraction: {suffix}")


def _extract_pdf_text_layer(file_path: Path) -> TextExtractionResult:
    import fitz  # PyMuPDF

    doc = fitz.open(file_path)
    try:
        parts = [page.get_text() for page in doc]
        page_count = doc.page_count
    finally:
        doc.close()
    text = "\n".join(parts).strip()
    # Near-empty text layer ⇒ likely scanned; do not OCR here.
    ocr_needed = len(text) < 20 and page_count > 0
    notes = None
    if ocr_needed:
        notes = (
            "PDF text layer empty or near-empty; document may be scanned. "
            "OCR not run — operator can re-process with OCR later."
        )
    return TextExtractionResult(
        text=text,
        page_count=page_count,
        char_count=len(text),
        method="pymupdf_text_layer",
        ocr_needed=ocr_needed,
        notes=notes,
    )
