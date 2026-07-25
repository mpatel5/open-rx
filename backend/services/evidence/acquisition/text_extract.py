"""Text extraction for acquired evidence documents (PDF text layer / plain text).

Uses PyMuPDF (already a project dependency). Does not OCR scanned pages;
callers should record ``text_extraction.ocr_needed`` when the layer is empty.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class PdfPageExtraction:
    page_number: int
    char_count: int
    suspected_scanned: bool
    table_count: int


@dataclass(frozen=True)
class TextExtractionResult:
    text: str
    page_count: int | None
    char_count: int
    method: str
    ocr_needed: bool
    notes: str | None = None


@dataclass(frozen=True)
class DetailedTextExtractionResult(TextExtractionResult):
    pages: list[PdfPageExtraction] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    low_text_pages: list[int] = field(default_factory=list)
    scanned_pages: list[int] = field(default_factory=list)
    detected_tables: int = 0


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
        return extract_pdf_detailed(file_path)
    raise ValueError(f"Unsupported evidence file type for text extraction: {suffix}")


def extract_pdf_detailed(file_path: Path) -> DetailedTextExtractionResult:
    """Extract PDF text with per-page diagnostics for governed ingestion reports."""
    import fitz  # PyMuPDF

    warnings: list[str] = []
    pages: list[PdfPageExtraction] = []
    low_text_pages: list[int] = []
    scanned_pages: list[int] = []
    detected_tables = 0
    try:
        doc = fitz.open(file_path)
    except Exception as exc:
        raise ValueError(f"Malformed or unreadable PDF: {file_path}") from exc
    try:
        parts: list[str] = []
        for index, page in enumerate(doc, start=1):
            text = page.get_text() or ""
            char_count = len(text.strip())
            table_count = 0
            try:
                table_count = len(page.find_tables().tables)
            except Exception:
                warnings.append(f"page_{index}_table_detection_failed")
            suspected_scanned = char_count < 20
            if suspected_scanned:
                scanned_pages.append(index)
            if char_count < 40:
                low_text_pages.append(index)
            detected_tables += table_count
            pages.append(
                PdfPageExtraction(
                    page_number=index,
                    char_count=char_count,
                    suspected_scanned=suspected_scanned,
                    table_count=table_count,
                )
            )
            parts.append(text)
        page_count = doc.page_count
    finally:
        doc.close()

    text = "\n".join(parts).strip()
    ocr_needed = bool(scanned_pages) and len(text) < 40
    notes = None
    if ocr_needed:
        notes = (
            "PDF text layer empty or near-empty on one or more pages; document may be scanned. "
            "OCR not run — operator can re-process with OCR later."
        )
        warnings.append("ocr_needed")
    return DetailedTextExtractionResult(
        text=text,
        page_count=page_count,
        char_count=len(text),
        method="pymupdf_text_layer",
        ocr_needed=ocr_needed,
        notes=notes,
        pages=pages,
        warnings=warnings,
        low_text_pages=low_text_pages,
        scanned_pages=scanned_pages,
        detected_tables=detected_tables,
    )


def _extract_pdf_text_layer(file_path: Path) -> TextExtractionResult:
    detailed = extract_pdf_detailed(file_path)
    return TextExtractionResult(
        text=detailed.text,
        page_count=detailed.page_count,
        char_count=detailed.char_count,
        method=detailed.method,
        ocr_needed=detailed.ocr_needed,
        notes=detailed.notes,
    )
