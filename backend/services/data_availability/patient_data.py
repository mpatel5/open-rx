"""Patient data availability primitives — tri-state aware.

These helpers report what is *known* about a patient without ever coercing an
unknown value into a definite one. ``pregnant is None`` means "not documented",
which is clinically distinct from ``pregnant is False``.
"""

from __future__ import annotations

# Matches backend.services.clinical.contraindication_detection._pregnancy_applicable.
PREGNANCY_MAX_AGE = 55

RENAL_LAB_KEYS = ("egfr", "crcl", "creatinine")


def _labs(patient: dict | None) -> dict:
    return (patient or {}).get("labs") or {}


def _sex(patient: dict | None) -> str:
    return ((patient or {}).get("sex") or "").strip().lower()


def has_lab(patient: dict | None, key: str) -> bool:
    return _labs(patient).get(key) is not None


def has_renal_function(patient: dict | None) -> bool:
    labs = _labs(patient)
    return any(labs.get(key) is not None for key in RENAL_LAB_KEYS)


def pregnancy_applicable(patient: dict | None) -> bool:
    """Pregnancy/lactation questions apply only for non-male patients of plausible age."""
    patient = patient or {}
    if _sex(patient) == "male":
        return False
    age = patient.get("age")
    if age is not None and int(age) >= PREGNANCY_MAX_AGE:
        return False
    return True


def pregnancy_status(patient: dict | None) -> str:
    """Return 'pregnant' | 'not_pregnant' | 'unknown' | 'not_applicable'."""
    patient = patient or {}
    flag = patient.get("pregnant")
    if flag is True:
        return "pregnant"
    if flag is False:
        return "not_pregnant"
    if not pregnancy_applicable(patient):
        return "not_applicable"
    return "unknown"


def breastfeeding_status(patient: dict | None) -> str:
    """Return 'breastfeeding' | 'not_breastfeeding' | 'unknown' | 'not_applicable'."""
    patient = patient or {}
    flag = patient.get("breastfeeding")
    if flag is True:
        return "breastfeeding"
    if flag is False:
        return "not_breastfeeding"
    # Same demographic gate as pregnancy: do not treat unknown lactation status
    # as a data gap for male patients or postmenopausal age.
    if not pregnancy_applicable(patient):
        return "not_applicable"
    return "unknown"
