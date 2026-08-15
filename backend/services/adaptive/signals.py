"""Extract structured medication knowledge signals from DailyMed label text.

Signals are keyword/pattern detections against labeling sections — not
medication-specific interview workflows.

Lab extraction identifies monitoring / baseline / dose-adjustment laboratory
mentions from FDA labeling. It does not invent reference ranges or interpret
abnormal values. Runtime extraction from fetched sections is the current path;
durable SPL-ingest indexing can be added later as an optimization.
"""

from __future__ import annotations

import re
from typing import Any

# Strong pregnancy risk language (contraindication / boxed-style).
# Include "pregnant patients" phrasing used on older sulfonamide SPLs, not only
# the literal "contraindicated in pregnancy" form.
_PREGNANCY_STRONG = (
    "contraindicated in pregnancy",
    "contraindicated during pregnancy",
    "contraindicated in pregnant",
    "contraindicated during pregnant",
    "do not use in pregnancy",
    "do not use during pregnancy",
    "should not be used during pregnancy",
    "avoid use during pregnancy",
    "embryo-fetal toxicity",
    "embryofetal toxicity",
    "teratogenic",
    "teratogen",
    "abortifacient",
    "kernicterus",
    "verify pregnancy status",
    "pregnancy test",
    "females of reproductive potential",
)

_PREGNANCY_GENERAL = (
    "pregnancy",
    "pregnant",
    "fetal",
    "trimester",
)

_HEPATIC = (
    "hepatotoxicity",
    "hepatic toxicity",
    "liver toxicity",
    "hepatic failure",
    "liver failure",
    "hepatic impairment",
    "liver disease",
    "transaminase",
    "aminotransferase",
    "elevated liver",
    "monitor liver",
    "liver function test",
    "hepatic enzyme",
    "alanine aminotransferase",
    "aspartate aminotransferase",
)

_MYELO = (
    "bone marrow suppression",
    "bone marrow toxicity",
    "myelosuppression",
    "pancytopenia",
    "neutropenia",
    "thrombocytopenia",
    "aplastic anemia",
    "severe hematologic",
)

_RENAL = (
    "renal impairment",
    "renal dosing",
    "dose adjust",
    "dosage adjustment",
    "creatinine clearance",
    "crcl",
    "egfr",
    "severe renal",
    "end-stage renal",
    "dialysis",
    "kidney impairment",
)

_LACTATION = (
    "lactation",
    "breastfeeding",
    "breast feeding",
    "nursing mothers",
    "nursing mother",
)

_ACUTE_THERAPY = (
    "duration of therapy",
    "days of therapy",
    "for 3 days",
    "for 5 days",
    "for 7 days",
    "for 10 days",
    "for 14 days",
    "complete the full course",
    "urinary tract infection",
    "bacterial infection",
    "skin infection",
    "acute bacterial",
)

# Indication only when labeling implies course/dose varies by treated condition.
_INDICATION_DEPENDENT = (
    "depending on the indication",
    "depending upon the indication",
    "based on the indication",
    "for the treatment of",
    "indicated for the treatment",
    "dosage and administration varies",
    "dose depends on",
    "uncomplicated urinary tract infection",
    "complicated urinary tract infection",
    "skin and skin structure",
    "community acquired pneumonia",
    "community-acquired pneumonia",
)

# Sections where monitoring / dosing lab guidance is commonly buried.
_MONITORING_SECTION_KEYS = (
    "boxed_warning",
    "contraindications",
    "warnings",
    "warnings_and_precautions",
    "hypersensitivity",
    "lactation",
    "dosage_and_administration",
    "use_in_specific_populations",
    "laboratory_tests",
    "dosing_excerpt",
)

# Language that makes a lab mention prescribing- or monitoring-relevant.
_MONITORING_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"monitor(?:ing|ed)?|baseline|periodically|regularly|"
    r"laboratory|lab(?:oratory)?\s+tests?|obtain|check|"
    r"before\s+(?:initiating|starting|treatment)|prior\s+to|"
    r"dose\s+adjust(?:ment|ed)?|dosage\s+adjustment|adjust(?:ed|ment)?\s+(?:the\s+)?dose|"
    r"based\s+on|depending\s+on|"
    r"renal\s+(?:function|impairment|dosing|clearance)|"
    r"hepatic\s+(?:function|impairment|dosing)|"
    r"liver\s+function|kidney\s+function|"
    r"creatinine\s+clearance|crcl|egfr|"
    r"contraindicated|do\s+not\s+use|use\s+caution|"
    r"severe\s+(?:renal|hepatic)|"
    r"therapeutic\s+(?:range|monitoring)|inr\s+target"
    r")\b",
    re.I,
)

# Explicit lab / panel phrases → canonical intake keys.
# Kidney panels offer creatinine and optional eGFR (patient may have either).
_LAB_MENTION_SPECS: tuple[dict[str, Any], ...] = (
    {
        "keys": ("creatinine", "egfr"),
        "pattern": re.compile(
            r"\b(?:serum\s+)?creatinine(?!\s+clearance)\b|\bscr\b",
            re.I,
        ),
        "why": "Label recommends monitoring renal function / dose adjustment.",
        "panel": "kidney",
        "label": "Creatinine",
        "unit": "mg/dL",
        "required": True,
    },
    {
        "keys": ("creatinine", "egfr"),
        "pattern": re.compile(
            r"\b(?:creatinine\s+clearance|crcl|cr\s*cl|egfr|estimated\s+gfr)\b",
            re.I,
        ),
        "why": "Label recommends monitoring renal function / dose adjustment.",
        "panel": "kidney",
        "label": "Creatinine",
        "unit": "mg/dL",
        "required": True,
    },
    {
        "keys": ("creatinine", "egfr"),
        "pattern": re.compile(r"\b(?:renal|kidney)\s+function\b", re.I),
        "why": "Label recommends monitoring renal function / dose adjustment.",
        "panel": "kidney",
        "label": "Creatinine",
        "unit": "mg/dL",
        "required": True,
    },
    {
        "keys": ("potassium",),
        "pattern": re.compile(
            r"\b(?:serum\s+)?potassium\b|\bhyperkalemia\b|\bhypokalemia\b",
            re.I,
        ),
        "why": "Label recommends monitoring electrolytes with this medicine.",
        "panel": "kidney",
        "label": "Potassium",
        "unit": "mEq/L",
        "required": True,
    },
    {
        "keys": ("ast", "alt"),
        "pattern": re.compile(
            r"\b(?:ast|alt|sgot|sgpt|transaminases?|aminotransferases?|"
            r"liver\s+function\s+tests?|lfts?|hepatic\s+enzymes?|"
            r"liver\s+enzymes?|liver\s+function)\b",
            re.I,
        ),
        "why": "Label recommends monitoring liver function.",
        "panel": "liver",
        "labels": {"ast": "AST", "alt": "ALT"},
        "unit": "U/L",
        "required": True,
    },
    {
        "keys": ("bilirubin",),
        "pattern": re.compile(r"\bbilirubin\b", re.I),
        "why": "Label recommends monitoring liver function.",
        "panel": "liver",
        "label": "Bilirubin",
        "unit": "mg/dL",
        "required": False,
    },
    {
        "keys": ("albumin",),
        "pattern": re.compile(r"\balbumin\b", re.I),
        "why": "Label recommends monitoring liver function.",
        "panel": "liver",
        "label": "Albumin",
        "unit": "g/dL",
        "required": False,
    },
    {
        "keys": ("wbc", "hemoglobin", "platelets"),
        "pattern": re.compile(
            r"\b(?:complete\s+blood\s+count|cbc|blood\s+counts?|"
            r"hematologic(?:al)?\s+(?:monitoring|parameters|toxicity)|"
            r"bone\s+marrow\s+suppression|myelosuppression)\b",
            re.I,
        ),
        "why": "Label recommends monitoring blood counts.",
        "panel": "blood_count",
        "labels": {
            "wbc": "WBC",
            "hemoglobin": "Hemoglobin",
            "platelets": "Platelets",
        },
        "units": {
            "wbc": "×10³/µL",
            "hemoglobin": "g/dL",
            "platelets": "×10³/µL",
        },
        "required": False,
    },
    {
        "keys": ("wbc",),
        "pattern": re.compile(r"\b(?:wbc|white\s+blood\s+cell|leukocyte)\b", re.I),
        "why": "Label recommends monitoring blood counts.",
        "panel": "blood_count",
        "label": "WBC",
        "unit": "×10³/µL",
        "required": False,
    },
    {
        "keys": ("hemoglobin",),
        "pattern": re.compile(r"\b(?:hemoglobin|haemoglobin|hgb|hb)\b", re.I),
        "why": "Label recommends monitoring blood counts.",
        "panel": "blood_count",
        "label": "Hemoglobin",
        "unit": "g/dL",
        "required": False,
    },
    {
        "keys": ("platelets",),
        "pattern": re.compile(r"\b(?:platelets?|thrombocytopenia|platelet\s+count)\b", re.I),
        "why": "Label recommends monitoring blood counts.",
        "panel": "blood_count",
        "label": "Platelets",
        "unit": "×10³/µL",
        "required": False,
    },
    {
        "keys": ("inr",),
        "pattern": re.compile(
            r"\b(?:inr|international\s+normalized\s+ratio|prothrombin\s+time|pt/inr)\b",
            re.I,
        ),
        "why": "Label recommends monitoring anticoagulation (INR).",
        "panel": "coagulation",
        "label": "INR",
        "unit": "",
        "required": True,
    },
)

# Domain language that implies baseline labs even without naming a specific test
# (labs affect prescribing / monitoring is implied by impairment or toxicity risk).
_DOMAIN_LAB_FALLBACKS: tuple[tuple[tuple[str, ...], tuple[str, ...], str], ...] = (
    (
        ("renal_dosing",),
        ("creatinine", "egfr"),
        "Label includes renal dosing / impairment considerations.",
    ),
    (
        ("hepatotoxicity",),
        ("ast", "alt"),
        "Label includes hepatotoxicity / hepatic impairment language.",
    ),
    (
        ("myelosuppression",),
        ("wbc", "hemoglobin", "platelets"),
        "Label includes bone marrow suppression language.",
    ),
)

_LAB_META: dict[str, dict[str, Any]] = {
    "creatinine": {
        "label": "Creatinine",
        "unit": "mg/dL",
        "panel": "kidney",
        "panel_title": "Kidney Function",
        "required": True,
        "why": "Label recommends monitoring renal function / dose adjustment.",
    },
    "egfr": {
        "label": "eGFR",
        "unit": "mL/min/1.73 m²",
        "panel": "kidney",
        "panel_title": "Kidney Function",
        "required": False,
        "why": "Enter eGFR from your lab report if you have it (or creatinine).",
    },
    "weight_kg": {
        "label": "Weight",
        "unit": "kg",
        "panel": "kidney",
        "panel_title": "Kidney Function",
        "required": False,
        "why": "Needed to estimate creatinine clearance (CrCl) from your creatinine.",
    },
    "potassium": {
        "label": "Potassium",
        "unit": "mEq/L",
        "panel": "kidney",
        "panel_title": "Kidney Function",
        "required": True,
        "why": "Label recommends monitoring electrolytes with this medicine.",
    },
    "ast": {
        "label": "AST",
        "unit": "U/L",
        "panel": "liver",
        "panel_title": "Liver Function",
        "required": True,
        "why": "Label recommends monitoring liver function.",
    },
    "alt": {
        "label": "ALT",
        "unit": "U/L",
        "panel": "liver",
        "panel_title": "Liver Function",
        "required": True,
        "why": "Label recommends monitoring liver function.",
    },
    "bilirubin": {
        "label": "Bilirubin",
        "unit": "mg/dL",
        "panel": "liver",
        "panel_title": "Liver Function",
        "required": False,
        "why": "Label recommends monitoring liver function.",
    },
    "albumin": {
        "label": "Albumin",
        "unit": "g/dL",
        "panel": "liver",
        "panel_title": "Liver Function",
        "required": False,
        "why": "Label recommends monitoring liver function.",
    },
    "wbc": {
        "label": "WBC",
        "unit": "×10³/µL",
        "panel": "blood_count",
        "panel_title": "Blood Counts",
        "required": False,
        "why": "Label recommends monitoring blood counts.",
    },
    "hemoglobin": {
        "label": "Hemoglobin",
        "unit": "g/dL",
        "panel": "blood_count",
        "panel_title": "Blood Counts",
        "required": False,
        "why": "Label recommends monitoring blood counts.",
    },
    "platelets": {
        "label": "Platelets",
        "unit": "×10³/µL",
        "panel": "blood_count",
        "panel_title": "Blood Counts",
        "required": False,
        "why": "Label recommends monitoring blood counts.",
    },
    "inr": {
        "label": "INR",
        "unit": "",
        "panel": "coagulation",
        "panel_title": "Coagulation",
        "required": True,
        "why": "Label recommends monitoring anticoagulation (INR).",
    },
}


def _section_texts(sections: dict[str, Any] | None, extra_text: str | None = None) -> list[tuple[str, str]]:
    """Return (section_key, text) pairs used for monitoring extraction."""
    out: list[tuple[str, str]] = []
    for key in _MONITORING_SECTION_KEYS:
        value = (sections or {}).get(key)
        if isinstance(value, list):
            for item in value:
                if item:
                    out.append((key, str(item)))
        elif value:
            out.append((key, str(value)))
    if extra_text:
        out.append(("extra_text", str(extra_text)))
    return out


def _blob(sections: dict[str, Any] | None, extra_text: str | None = None) -> str:
    parts = [text for _key, text in _section_texts(sections, extra_text)]
    return re.sub(r"\s+", " ", " ".join(parts)).lower()


def _has_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(n in text for n in needles)


def _first_matching_section(
    sections: dict[str, Any] | None,
    needles: tuple[str, ...],
    *,
    extra_text: str | None = None,
    prefer_keys: tuple[str, ...] | None = None,
) -> str | None:
    """Return the first labeling section key that contains any needle."""
    ordered_keys = list(prefer_keys or ()) + [
        key for key, _text in _section_texts(sections, extra_text)
        if key not in (prefer_keys or ())
    ]
    seen: set[str] = set()
    for key in ordered_keys:
        if key in seen:
            continue
        seen.add(key)
        value = (sections or {}).get(key) if key != "extra_text" else extra_text
        if key == "extra_text":
            blob = str(extra_text or "").lower()
        elif isinstance(value, list):
            blob = " ".join(str(item) for item in value if item).lower()
        else:
            blob = str(value or "").lower()
        if blob and _has_any(blob, needles):
            return key
    return None


def _sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return []
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]


def _lab_entry(key: str, *, why: str | None = None, source_section: str | None = None) -> dict[str, Any]:
    meta = _LAB_META[key]
    entry = {
        "key": key,
        "label": meta["label"],
        "unit": meta["unit"],
        "required": meta["required"],
        "panel": meta["panel"],
        "panel_title": meta["panel_title"],
        "why": why or meta["why"],
    }
    if source_section:
        entry["source_section"] = source_section
    return entry


def extract_monitoring_labs(
    sections: dict[str, Any] | None,
    *,
    extra_text: str | None = None,
    domain_signals: dict[str, bool] | None = None,
) -> list[dict[str, Any]]:
    """
    Identify recommended lab tests from DailyMed monitoring / baseline /
    dose-adjustment language.

    Prefers explicit lab mentions near monitoring or prescribing-relevant cues.
    Falls back to coarse domain signals (renal / hepatic / myelosuppression)
    only when those signals fired from labeling — never invents labs from empty
    text. Does not parse monitoring frequency or interpret values.
    """
    found: dict[str, dict[str, Any]] = {}

    def add_keys(keys: tuple[str, ...] | list[str], *, why: str, section: str | None):
        for key in keys:
            if key not in _LAB_META:
                continue
            if key not in found:
                found[key] = _lab_entry(key, why=why, source_section=section)
            elif why and why not in (found[key].get("why") or ""):
                # Keep the more specific monitoring why when both apply.
                if "recommends monitoring" in why and "includes" in (found[key].get("why") or ""):
                    found[key]["why"] = why

    for section_key, raw in _section_texts(sections, extra_text):
        # Laboratory Tests section is inherently monitoring-relevant.
        section_is_lab = section_key == "laboratory_tests"
        for sentence in _sentences(raw):
            lower = sentence.lower()
            if not section_is_lab and not _MONITORING_CONTEXT_RE.search(lower):
                continue
            for spec in _LAB_MENTION_SPECS:
                if spec["pattern"].search(sentence):
                    add_keys(spec["keys"], why=spec["why"], section=section_key)

    # Domain fallbacks: labs affect prescribing even when a specific assay is unnamed.
    signals = domain_signals or {}
    for signal_keys, lab_keys, why in _DOMAIN_LAB_FALLBACKS:
        if any(signals.get(k) for k in signal_keys):
            for key in lab_keys:
                if key not in found:
                    add_keys((key,), why=why, section=None)

    # Stable order for panels / tests.
    order = list(_LAB_META.keys())
    return [found[k] for k in order if k in found]


def extract_label_signals(
    sections: dict[str, Any] | None,
    *,
    extra_text: str | None = None,
    curated_triggers: set[str] | None = None,
) -> dict[str, Any]:
    """Return structured signals inferred from DailyMed labeling text."""
    text = _blob(sections, extra_text)
    # curated_triggers retained for call-site compat; always empty in production.
    curated = curated_triggers or set()

    boxed = bool((sections or {}).get("boxed_warning"))
    pregnancy_from_label = _has_any(text, _PREGNANCY_STRONG) or (
        boxed and _has_any(text, _PREGNANCY_GENERAL)
    )
    pregnancy = pregnancy_from_label or ("pregnancy" in curated)

    hepatic = _has_any(text, _HEPATIC) or ("hepatic_impairment" in curated)
    myelosuppression = _has_any(text, _MYELO)
    renal = _has_any(text, _RENAL) or ("severe_renal_impairment" in curated) or ("anuria" in curated)
    lactation = _has_any(text, _LACTATION) or ("lactation" in curated)
    acute_therapy = _has_any(text, _ACUTE_THERAPY)
    indication_dependent = _has_any(text, _INDICATION_DEPENDENT)

    domain = {
        "hepatotoxicity": hepatic,
        "myelosuppression": myelosuppression,
        "renal_dosing": renal,
    }
    monitoring_labs = extract_monitoring_labs(
        sections,
        extra_text=extra_text,
        domain_signals=domain,
    )

    # Section provenance for follow-up question attribution (when known).
    signal_sections: dict[str, str | None] = {
        "pregnancy_risk": (
            _first_matching_section(
                sections,
                _PREGNANCY_STRONG,
                extra_text=extra_text,
                prefer_keys=("boxed_warning", "contraindications", "warnings"),
            )
            or (
                "boxed_warning"
                if boxed and _has_any(text, _PREGNANCY_GENERAL)
                else None
            )
        ),
        "hepatotoxicity": _first_matching_section(
            sections,
            _HEPATIC,
            extra_text=extra_text,
            prefer_keys=("boxed_warning", "warnings", "warnings_and_precautions"),
        ),
        "myelosuppression": _first_matching_section(
            sections,
            _MYELO,
            extra_text=extra_text,
            prefer_keys=("boxed_warning", "warnings", "warnings_and_precautions"),
        ),
        "renal_dosing": _first_matching_section(
            sections,
            _RENAL,
            extra_text=extra_text,
            prefer_keys=("warnings", "dosage_and_administration", "use_in_specific_populations"),
        ),
        "lactation_risk": _first_matching_section(
            sections,
            _LACTATION,
            extra_text=extra_text,
            prefer_keys=("lactation", "use_in_specific_populations", "warnings"),
        ),
        "acute_therapy": _first_matching_section(
            sections,
            _ACUTE_THERAPY,
            extra_text=extra_text,
            prefer_keys=("dosage_and_administration", "warnings", "dosing_excerpt"),
        ),
        "indication_dependent": _first_matching_section(
            sections,
            _INDICATION_DEPENDENT,
            extra_text=extra_text,
            prefer_keys=("dosage_and_administration", "warnings", "dosing_excerpt"),
        ),
    }

    return {
        "pregnancy_risk": pregnancy,
        "hepatotoxicity": hepatic,
        "myelosuppression": myelosuppression,
        "renal_dosing": renal,
        "lactation_risk": lactation,
        "boxed_warning": boxed,
        "acute_therapy": acute_therapy,
        "indication_dependent": indication_dependent,
        "monitoring_labs": monitoring_labs,
        "signal_sections": signal_sections,
        "has_label_text": bool(text.strip()),
        "curated_triggers": sorted(curated),
    }
