"""Register all clinical formulas with the calculation engine."""

from backend.services.calculations.formulas import body_metrics as body_metrics
from backend.services.calculations.formulas import electrolytes as electrolytes
from backend.services.calculations.formulas import hematology as hematology
from backend.services.calculations.formulas import hepatic as hepatic
from backend.services.calculations.formulas import renal as renal

__all__ = [
    "body_metrics",
    "electrolytes",
    "hematology",
    "hepatic",
    "renal",
]
