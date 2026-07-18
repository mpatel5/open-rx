"""
OpenRx Module: Clinical Calculation Engine

HARDCODED
----------
• Formula coefficients and score cut-points (CKD-EPI 2021, Cockcroft–Gault,
  Mosteller BSA, Payne calcium, Child–Pugh, MELD, R-ratio thresholds)
• Citation URLs / PMIDs in ``sources.py``

DYNAMIC
-------
• Patient labs and demographics passed as ``inputs`` to ``compute()``

NOT ENABLED
-----------
• Clinical interpretation / reference ranges beyond score definitions
• LLM-assisted calculation

Original publications cited in ``sources.py``:
• Cockcroft DW, Gault MH. Nephron. 1976. PMID 1244564
• Mosteller RD. N Engl J Med. 1987. DOI 10.1056/NEJM198710223171717
• Inker LA et al. N Engl J Med. 2021. https://www.nejm.org/doi/full/10.1056/NEJMoa2102953
• Pugh RNH et al. Br J Surg. 1973. PMID 4541913

Public API:
  compute(name, inputs) -> structured result
  try_compute(name, inputs) -> result or {ok: False, ...}
  list_formulas() -> registry metadata + citations
"""

from __future__ import annotations

from backend.services.calculations.engine import (
    CalculationError,
    compute,
    get_formula,
    list_formulas,
    try_compute,
)
from backend.services.calculations.sources import FORMULA_CITATIONS, citations_for

# Side-effect: register formulas on import.
from backend.services.calculations import formulas as _formulas  # noqa: F401

__all__ = [
    "CalculationError",
    "FORMULA_CITATIONS",
    "citations_for",
    "compute",
    "get_formula",
    "list_formulas",
    "try_compute",
]
