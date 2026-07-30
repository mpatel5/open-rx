"""Documentation renderers.

OpenRx performs the clinical reasoning once and produces canonical clinical
objects (recommendation registry, medication dispositions, data completeness,
data consistency, findings). These renderers are thin projections of that same
intelligence into role-specific documentation — the note is not the product,
the reasoning engine is.

Every renderer reads the SAME Data Availability / Consistency contract, so
missing and conflicting data are represented identically across note types
(e.g. "eGFR unavailable", "Unable to verify renal dosing", "Conflicting eGFR").
"""

from backend.services.documentation.note_context import build_note_context
from backend.services.documentation.renderers import (
    NOTE_RENDERERS,
    render_note,
)

__all__ = ["build_note_context", "render_note", "NOTE_RENDERERS"]
