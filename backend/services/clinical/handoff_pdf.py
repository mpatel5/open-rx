"""Generate clinician completion-note PDFs for patient handoff delivery."""

from __future__ import annotations

import os
import re
from pathlib import Path

import fitz

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DIR = _REPO_ROOT / "data" / "db" / "handoff_notes"


def _notes_dir() -> Path:
    configured = os.environ.get("OPENRX_HANDOFF_NOTES_DIR", "").strip()
    path = Path(configured) if configured else _DEFAULT_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def completion_pdf_path(submission_id: str) -> Path:
    safe_id = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(submission_id or "").strip()) or "note"
    return _notes_dir() / f"{safe_id}.pdf"


def build_completion_note_pdf(
    *,
    note: str,
    clinician_name: str,
    patient_name: str,
    completed_at: str | None = None,
) -> bytes:
    """Return a simple multi-page PDF for a clinician completion note."""
    clean_note = str(note or "").strip()
    if not clean_note:
        raise ValueError("Note text is required to build a PDF.")

    doc = fitz.open()
    page = doc.new_page(width=612, height=792)  # US Letter
    margin = 54
    width = page.rect.width - (margin * 2)
    y = margin

    title = "OpenRx clinician note"
    meta_lines = [
        f"Clinician: {clinician_name or 'OpenRx clinician'}",
        f"Patient: {patient_name or 'Patient'}",
    ]
    if completed_at:
        meta_lines.append(f"Completed: {completed_at}")

    y = _write_block(page, title, margin, y, width, fontsize=16, fontname="helv") + 10
    for line in meta_lines:
        y = _write_block(page, line, margin, y, width, fontsize=10, fontname="helv") + 2
    y += 8
    y = _write_block(page, "—" * 48, margin, y, width, fontsize=10, fontname="helv") + 10

    for paragraph in clean_note.splitlines() or [clean_note]:
        text = paragraph if paragraph.strip() else " "
        while text:
            page, y = _ensure_space(doc, page, y, margin)
            consumed, y = _write_wrapped(page, text, margin, y, width, fontsize=11, fontname="helv")
            text = text[consumed:]
            if not text:
                y += 6

    y += 12
    page, y = _ensure_space(doc, page, y, margin)
    _write_block(
        page,
        "This note is for care discussion and does not replace clinical judgment.",
        margin,
        y,
        width,
        fontsize=9,
        fontname="helv",
    )

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def write_completion_note_pdf(
    submission_id: str,
    *,
    note: str,
    clinician_name: str,
    patient_name: str,
    completed_at: str | None = None,
) -> Path:
    pdf_bytes = build_completion_note_pdf(
        note=note,
        clinician_name=clinician_name,
        patient_name=patient_name,
        completed_at=completed_at,
    )
    path = completion_pdf_path(submission_id)
    path.write_bytes(pdf_bytes)
    return path


def _ensure_space(doc: fitz.Document, page: fitz.Page, y: float, margin: float):
    if y <= page.rect.height - margin - 24:
        return page, y
    page = doc.new_page(width=page.rect.width, height=page.rect.height)
    return page, margin


def _write_block(
    page: fitz.Page,
    text: str,
    x: float,
    y: float,
    width: float,
    *,
    fontsize: float,
    fontname: str,
) -> float:
    _, end_y = _write_wrapped(page, text, x, y, width, fontsize=fontsize, fontname=fontname)
    return end_y


def _write_wrapped(
    page: fitz.Page,
    text: str,
    x: float,
    y: float,
    width: float,
    *,
    fontsize: float,
    fontname: str,
) -> tuple[int, float]:
    """Write as much of text as fits on this page; return (chars_consumed, next_y)."""
    remaining = text
    consumed = 0
    line_height = fontsize + 4
    bottom = page.rect.height - 54

    while remaining and y + line_height <= bottom:
        # Fit one visual line.
        low, high = 1, len(remaining)
        fit = 1
        while low <= high:
            mid = (low + high) // 2
            candidate = remaining[:mid]
            if fitz.get_text_length(candidate, fontname=fontname, fontsize=fontsize) <= width:
                fit = mid
                low = mid + 1
            else:
                high = mid - 1

        # Prefer breaking on whitespace when truncating mid-word.
        line = remaining[:fit]
        if fit < len(remaining):
            space = line.rfind(" ")
            if space >= 8:
                fit = space + 1
                line = remaining[:fit]

        page.insert_text(
            (x, y + fontsize),
            line.rstrip() or " ",
            fontname=fontname,
            fontsize=fontsize,
            color=(0, 0, 0),
        )
        remaining = remaining[fit:]
        consumed += fit
        y += line_height

    return consumed, y
