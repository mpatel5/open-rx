"""Backward-compatible re-export of the guideline rule catalog."""

from backend.data.guideline_catalog import GUIDELINE_DOCUMENTS, GUIDELINE_RULES

__all__ = ["GUIDELINE_DOCUMENTS", "GUIDELINE_RULES"]
