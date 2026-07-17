"""Adaptive clinical interview engine driven by DailyMed + patient context."""

from backend.services.adaptive.engine import evaluate_adaptive_intake

__all__ = ["evaluate_adaptive_intake"]
