"""Clinical Intelligence finding-family producers."""

from backend.services.intelligence.families.allergies import (
    EMPTY_ALLERGY_REPORT,
    evaluate_allergy_findings,
    evaluate_allergy_report,
    findings_to_allergy_report,
)
from backend.services.intelligence.families.contraindications import (
    EMPTY_CONTRAINDICATION_REPORT,
    evaluate_contraindication_findings,
    evaluate_contraindication_report,
    is_contraindication_family_finding,
)
from backend.services.intelligence.families.duplicate_therapy import (
    EMPTY_DUPLICATE_THERAPY_REPORT,
    evaluate_duplicate_therapy_report,
)
from backend.services.intelligence.families.interactions import (
    EMPTY_INTERACTION_REPORT,
    evaluate_interaction_findings,
    evaluate_interaction_report,
    is_interaction_family_finding,
)
from backend.services.intelligence.families.hepatic_dosing import (
    EMPTY_HEPATIC_DOSE_REPORT,
    EMPTY_HEPATIC_OVERRIDE_REPORT,
    evaluate_hepatic_dose_findings,
    evaluate_hepatic_dose_reports,
    is_hepatic_dose_family_finding,
)
from backend.services.intelligence.families.lactation_guidance import (
    EMPTY_LACTATION_REPORT,
    evaluate_lactation_guidance_findings,
    evaluate_lactation_guidance_report,
    is_lactation_guidance_family_finding,
)
from backend.services.intelligence.families.geriatric_safety import (
    EMPTY_GERIATRIC_SAFETY_REPORT,
    evaluate_geriatric_safety_findings,
    evaluate_geriatric_safety_report,
    is_geriatric_safety_family_finding,
)
from backend.services.intelligence.families.reproductive_safety import (
    EMPTY_REPRODUCTIVE_SAFETY_REPORT,
    evaluate_reproductive_safety_findings,
    evaluate_reproductive_safety_report,
    is_reproductive_safety_family_finding,
)
from backend.services.intelligence.families.pregnancy_dosing import (
    EMPTY_PREGNANCY_DOSE_REPORT,
    evaluate_pregnancy_dose_findings,
    evaluate_pregnancy_dose_report,
    is_pregnancy_dose_family_finding,
)
from backend.services.intelligence.families.renal_dosing import (
    EMPTY_RENAL_DOSE_REPORT,
    evaluate_renal_dose_findings,
    evaluate_renal_dose_report,
    is_renal_dose_family_finding,
)

__all__ = [
    "EMPTY_ALLERGY_REPORT",
    "EMPTY_CONTRAINDICATION_REPORT",
    "EMPTY_DUPLICATE_THERAPY_REPORT",
    "EMPTY_INTERACTION_REPORT",
    "EMPTY_GERIATRIC_SAFETY_REPORT",
    "EMPTY_HEPATIC_DOSE_REPORT",
    "EMPTY_HEPATIC_OVERRIDE_REPORT",
    "EMPTY_LACTATION_REPORT",
    "EMPTY_PREGNANCY_DOSE_REPORT",
    "EMPTY_REPRODUCTIVE_SAFETY_REPORT",
    "EMPTY_RENAL_DOSE_REPORT",
    "evaluate_allergy_findings",
    "evaluate_allergy_report",
    "evaluate_contraindication_findings",
    "evaluate_contraindication_report",
    "evaluate_duplicate_therapy_report",
    "evaluate_interaction_findings",
    "evaluate_interaction_report",
    "evaluate_geriatric_safety_findings",
    "evaluate_geriatric_safety_report",
    "evaluate_hepatic_dose_findings",
    "evaluate_hepatic_dose_reports",
    "evaluate_lactation_guidance_findings",
    "evaluate_lactation_guidance_report",
    "evaluate_pregnancy_dose_findings",
    "evaluate_pregnancy_dose_report",
    "evaluate_reproductive_safety_findings",
    "evaluate_reproductive_safety_report",
    "evaluate_renal_dose_findings",
    "evaluate_renal_dose_report",
    "findings_to_allergy_report",
    "is_contraindication_family_finding",
    "is_interaction_family_finding",
    "is_geriatric_safety_family_finding",
    "is_hepatic_dose_family_finding",
    "is_lactation_guidance_family_finding",
    "is_pregnancy_dose_family_finding",
    "is_reproductive_safety_family_finding",
    "is_renal_dose_family_finding",
]
