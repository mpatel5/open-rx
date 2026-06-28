"""
Dose adjustment — FDA label rules + clinical guideline overrides.

Public API:
  build_dose_adjustment_report()  — full unified report
  build_*_dose_report()           — individual family reports
  evaluate_label_dose_rules()     — label engine only
  parse_dosing_excerpt()          — SPL text → rules (for tests/seeding)
"""

from backend.services.dosing.lab import corrected_calcium, enrich_electrolyte_labs
from backend.services.dosing.label_engine import (
    PEDIATRIC_AGE_MAX,
    TDM_LAB_KEYS,
    build_family_report,
    evaluate_label_dose_rules,
)
from backend.services.dosing.override_engine import evaluate_guideline_overrides
from backend.services.dosing.parser import (
    extract_rules_from_documents,
    find_interaction_clause,
    parse_dosing_excerpt,
    parse_geriatric_max_daily_mg,
    parse_interaction_max_daily_mg,
    parse_apixaban_dose_reduction_criteria,
    parse_renal_bands,
)
from backend.services.dosing.adjustments import (
    build_antibiotic_insulin_dose_report,
    build_dose_adjustment_report,
    build_electrolyte_dose_report,
    build_geriatric_dose_report,
    build_hepatic_dose_report,
    build_indication_dose_report,
    build_inr_dose_report,
    build_interaction_dose_report,
    build_pediatric_dose_report,
    build_pharmacogenomics_dose_report,
    build_renal_dose_report,
    build_statin_dose_report,
    build_tdm_dose_report,
    build_weight_dose_report,
)

__all__ = [
    "build_dose_adjustment_report",
    "build_renal_dose_report",
    "build_tdm_dose_report",
    "build_hepatic_dose_report",
    "build_pediatric_dose_report",
    "build_antibiotic_insulin_dose_report",
    "build_electrolyte_dose_report",
    "build_inr_dose_report",
    "build_interaction_dose_report",
    "build_geriatric_dose_report",
    "build_pharmacogenomics_dose_report",
    "build_statin_dose_report",
    "build_weight_dose_report",
    "build_indication_dose_report",
    "evaluate_label_dose_rules",
    "evaluate_guideline_overrides",
    "parse_dosing_excerpt",
    "parse_renal_bands",
    "extract_rules_from_documents",
    "corrected_calcium",
    "enrich_electrolyte_labs",
    "TDM_LAB_KEYS",
    "PEDIATRIC_AGE_MAX",
]
