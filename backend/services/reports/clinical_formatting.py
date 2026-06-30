"""Clinical display polish — acronyms, units, and clinician-facing wording."""

from __future__ import annotations

import re

_ACRONYM_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bcopd\b", re.I), "COPD"),
    (re.compile(r"\binr\b", re.I), "INR"),
    (re.compile(r"\begfr\b", re.I), "eGFR"),
    (re.compile(r"\bckd\b", re.I), "CKD"),
    (re.compile(r"\bbmp\b", re.I), "BMP"),
    (re.compile(r"\bhba1c\b", re.I), "HbA1c"),
    (re.compile(r"\bppi\b", re.I), "PPI"),
    (re.compile(r"\bnsaid\b", re.I), "NSAID"),
    (re.compile(r"\bsglt2\b", re.I), "SGLT2"),
    (re.compile(r"\baf\b", re.I), "AF"),
    (re.compile(r"\bbmi\b", re.I), "BMI"),
    (re.compile(r"\bpcv20\b", re.I), "PCV20"),
    (re.compile(r"\brsv\b", re.I), "RSV"),
    (re.compile(r"\bhf\b", re.I), "HF"),
    (re.compile(r"\bgi\b", re.I), "GI"),
    (re.compile(r"\braas\b", re.I), "RAAS"),
    (re.compile(r"\buspstf\b", re.I), "USPSTF"),
    (re.compile(r"\bada\b", re.I), "ADA"),
    (re.compile(r"\bkdigo\b", re.I), "KDIGO"),
)

_CONTINUE_MONITOR_RE = re.compile(
    r"\bcontinue\s+monitor\b",
    re.I,
)
_MONITOR_PREFIX_RE = re.compile(
    r"^(?:continue\s+)?monitor(?:ing)?\s+",
    re.I,
)
_EGFR_VALUE_RE = re.compile(
    r"(?:current\s+)?eGFR[:\s]+(\d+(?:\.\d+)?)(?!\d)(?!\s*[–-])",
    re.I,
)
_EGFR_RANGE_RE = re.compile(
    r"\beGFR[:\s]+(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)",
    re.I,
)
_EGFR_KEY_RE = re.compile(
    r"egfr[_\s]*ml[_\s]*min[_\s]*1[_\s]*73m2?",
    re.I,
)


def format_egfr(value: float | int | str | None) -> str:
    if value is None or value == "":
        return ""
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return polish_clinical_display(str(value))
    if numeric == int(numeric):
        numeric = int(numeric)
    return f"eGFR: {numeric} mL/min/1.73 m²"


def format_risk_value(key: str, value) -> str:
    normalized = (key or "").lower().replace(" ", "_")
    if normalized in {"egfr_ml_min_1_73m2", "egfr"}:
        return format_egfr(value)
    if normalized == "ckd_stage" and value is not None:
        return f"CKD stage {value}"
    if normalized == "ten_year_risk_percent" and value is not None:
        return f"10-year risk: {value}%"
    if normalized == "score" and value is not None:
        return f"Score: {value}"
    if normalized == "risk_category" and value:
        return f"Risk category: {polish_clinical_display(str(value))}"
    label = polish_clinical_display(normalized.replace("_", " "))
    if value is None:
        return label
    return f"{label}: {value}"


def format_monitoring_line(text: str | None) -> str:
    """Normalize a monitoring instruction for the Monitoring subsection."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    cleaned = _MONITOR_PREFIX_RE.sub("", cleaned)
    cleaned = _CONTINUE_MONITOR_RE.sub("continue monitoring", cleaned)
    cleaned = polish_clinical_display(cleaned)
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


def polish_clinical_display(text: str | None) -> str:
    """Apply acronym casing and common wording fixes to clinician-facing text."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""

    cleaned = _CONTINUE_MONITOR_RE.sub("continue monitoring", cleaned)
    cleaned = re.sub(
        r"\bmonitor\s+(potassium|creatinine|inr|lipid|blood pressure)\b",
        r"monitoring \1",
        cleaned,
        flags=re.I,
    )

    def _replace_egfr_value(match: re.Match[str]) -> str:
        prefix = "current " if match.group(0).lower().startswith("current") else ""
        return f"{prefix}{format_egfr(match.group(1))}"

    cleaned = _EGFR_RANGE_RE.sub(
        lambda m: f"eGFR {m.group(1)}–{m.group(2)}",
        cleaned,
    )
    cleaned = _EGFR_VALUE_RE.sub(_replace_egfr_value, cleaned)
    cleaned = _EGFR_KEY_RE.sub("eGFR", cleaned)
    cleaned = re.sub(
        r"(\d+(?:\.\d+)?)\s*ml/?min/?1\.?73m2?",
        lambda m: f"{m.group(1)} mL/min/1.73 m²",
        cleaned,
        flags=re.I,
    )

    for pattern, replacement in _ACRONYM_REPLACEMENTS:
        cleaned = pattern.sub(replacement, cleaned)

    return cleaned
