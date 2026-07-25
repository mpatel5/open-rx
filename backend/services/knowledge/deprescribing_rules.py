"""Static deprescribing knowledge — rule schemas, frameworks, and boundaries.

Legacy parity inventory
-----------------------
+-------------------------------+------------------------------------------+
| Legacy responsibility         | New owner                                |
+-------------------------------+------------------------------------------+
| Static medication/class rules | ``knowledge/deprescribing_catalog.py``   |
| Rule schemas/constants        | ``knowledge/deprescribing_rules.py``     |
| Matching and aggregation      | ``clinical/deprescribing_synthesis.py``  |
| Finding production            | ``intelligence/families/deprescribing.py`` |
| Report formatting             | CI family/report layer                   |
| Severity/ranking presentation | Policy                                   |
+-------------------------------+------------------------------------------+

No patient evaluation. No finding emission.
"""

from __future__ import annotations

from dataclasses import dataclass

DEPRESCRIBING_COVERAGE_NOTE = (
    "Deprescribing rules use curated AGS Beers, STOPP, and START-inspired medication-list checks."
)

FRAMEWORK_BEERS = "beers"
FRAMEWORK_STOPP = "stopp"
FRAMEWORK_START = "start"

FRAMEWORK_LABELS: dict[str, str] = {
    FRAMEWORK_BEERS: "AGS Beers Criteria",
    FRAMEWORK_STOPP: "STOPP/START criteria",
    FRAMEWORK_START: "START criteria",
}

SUPPORTED_FRAMEWORKS = frozenset(FRAMEWORK_LABELS)

ACTION_DEPRESCRIBE = "deprescribe"
ACTION_SWITCH_THERAPY = "switch_therapy"
ACTION_REVIEW_CONTINUATION = "review_continuation"
ACTION_START_THERAPY = "start_therapy"

ACTION_TYPES = frozenset({
    ACTION_DEPRESCRIBE,
    ACTION_SWITCH_THERAPY,
    ACTION_REVIEW_CONTINUATION,
    ACTION_START_THERAPY,
})

TAPER_REQUIRED_ACTIONS = frozenset({
    ACTION_DEPRESCRIBE,
    ACTION_SWITCH_THERAPY,
})

PRIORITY_BY_SEVERITY: dict[str, int] = {
    "high": 3,
    "moderate": 2,
    "low": 1,
    "none": 0,
}

DEFAULT_PRIORITY = 1

WITHDRAWAL_RISK_HIGH = "high"
WITHDRAWAL_RISK_MODERATE = "moderate"
WITHDRAWAL_RISK_LOW = "low"

WITHDRAWAL_RISK_LEVELS = frozenset({
    WITHDRAWAL_RISK_HIGH,
    WITHDRAWAL_RISK_MODERATE,
    WITHDRAWAL_RISK_LOW,
})

HIGH_WITHDRAWAL_RISK_KEYWORDS = frozenset({
    "benzodiazepine",
    "zolpidem",
    "zaleplon",
    "eszopiclone",
    "opioid",
    "morphine",
    "oxycodone",
    "hydrocodone",
    "codeine",
    "amitriptyline",
    "nortriptyline",
})

MODERATE_WITHDRAWAL_RISK_KEYWORDS = frozenset({
    "cyclobenzaprine",
    "methocarbamol",
    "carisoprodol",
    "gabapentin",
    "pregabalin",
    "glyburide",
})

TAPER_GUIDANCE_CODES: dict[str, str] = {
    "benzodiazepine": (
        "Taper slowly (e.g., 10–25% weekly) to avoid withdrawal and seizures."
    ),
    "zolpidem": (
        "Reduce by 25–50% every 1–2 weeks; expect rebound insomnia for 1–2 weeks."
    ),
    "zaleplon": (
        "Reduce by 25–50% every 1–2 weeks; expect rebound insomnia for 1–2 weeks."
    ),
    "eszopiclone": (
        "Reduce by 25–50% every 1–2 weeks; expect rebound insomnia for 1–2 weeks."
    ),
    "opioid": (
        "Gradual taper (5–10% every 1–2 weeks) with multimodal pain plan."
    ),
    "amitriptyline": (
        "Taper over 2–4 weeks to reduce cholinergic rebound and sleep disruption."
    ),
    "nortriptyline": "Taper over 2–4 weeks if discontinuing.",
    "gradual_reduction": (
        "Gradual dose reduction preferred over abrupt discontinuation when deprescribing."
    ),
    "shared_decision": (
        "No taper required unless discontinuation is chosen after shared decision-making."
    ),
}

MONITORING_GUIDANCE_CODES: dict[str, str] = {
    "benzodiazepine": "Monitor for withdrawal, falls, cognition, and sleep.",
    "zolpidem": "Monitor for falls, daytime sedation, confusion, and sleep quality.",
    "opioid": "Monitor pain control, withdrawal symptoms, and function.",
    "default": "Monitor for return of symptoms and withdrawal effects during taper.",
}

CONFLICT_GROUPS: dict[str, frozenset[str]] = {
    "continuation_vs_deprescribe": frozenset({
        ACTION_START_THERAPY,
        ACTION_REVIEW_CONTINUATION,
        ACTION_DEPRESCRIBE,
        ACTION_SWITCH_THERAPY,
    }),
}

PATIENT_SPECIFIC_RULE_FIELDS = frozenset({
    "age",
    "egfr",
    "crcl",
    "diagnoses",
    "conditions",
    "patient_goals",
    "findings",
    "current_findings",
    "pregnant",
    "pregnancy_trimester",
})


@dataclass(frozen=True)
class DeprescribingRule:
    rule_id: str
    medication_classes: tuple[str, ...]
    rationale_code: str
    action_type: str
    priority: int
    taper_required: bool
    source_id: str


@dataclass(frozen=True)
class DeprescribingMatcher:
    ingredient_keywords: tuple[str, ...]
    rxclass_keywords: tuple[str, ...]
    ingredient_rxcuis: tuple[str, ...]
    absent_ingredient_keywords: tuple[str, ...]
    absent_rxclass_keywords: tuple[str, ...]


@dataclass(frozen=True)
class DeprescribingTaperMetadata:
    guidance_code: str
    monitoring_code: str
    guidance_text: str
    monitoring_text: str


@dataclass(frozen=True)
class DeprescribingEvidenceDefaults:
    source: str
    reference_url: str
    citation: str
    last_reviewed: str
    evidence_level: str


def is_valid_action_type(action_type: str) -> bool:
    return action_type in ACTION_TYPES


def rationale_code_for_rule(rule_id: str) -> str:
    return rule_id.strip().lower()


def framework_for_source(source: str) -> str:
    normalized = (source or "").strip().lower()
    if "beers" in normalized:
        return FRAMEWORK_BEERS
    if normalized.startswith("start"):
        return FRAMEWORK_START
    if "stopp" in normalized:
        return FRAMEWORK_STOPP
    return "unknown"


def priority_for_severity(severity: str | None) -> int:
    return PRIORITY_BY_SEVERITY.get(str(severity or "low").lower(), DEFAULT_PRIORITY)


def taper_required_for_action(action_type: str) -> bool:
    return action_type in TAPER_REQUIRED_ACTIONS


def withdrawal_risk_for_classes(medication_classes: tuple[str, ...]) -> str:
    normalized = " ".join(medication_classes).lower()
    if any(keyword in normalized for keyword in HIGH_WITHDRAWAL_RISK_KEYWORDS):
        return WITHDRAWAL_RISK_HIGH
    if any(keyword in normalized for keyword in MODERATE_WITHDRAWAL_RISK_KEYWORDS):
        return WITHDRAWAL_RISK_MODERATE
    return WITHDRAWAL_RISK_LOW


def taper_metadata_for_classes(
    medication_classes: tuple[str, ...],
    *,
    action_type: str,
) -> DeprescribingTaperMetadata | None:
    if not taper_required_for_action(action_type):
        return None

    normalized = " ".join(medication_classes).lower()
    guidance_code = "gradual_reduction"
    monitoring_code = "default"
    for keyword, code in TAPER_GUIDANCE_CODES.items():
        if keyword in {"gradual_reduction", "shared_decision"}:
            continue
        if keyword in normalized:
            guidance_code = keyword
            break

    if action_type == ACTION_REVIEW_CONTINUATION:
        guidance_code = "shared_decision"

    return DeprescribingTaperMetadata(
        guidance_code=guidance_code,
        monitoring_code=monitoring_code,
        guidance_text=TAPER_GUIDANCE_CODES.get(
            guidance_code,
            TAPER_GUIDANCE_CODES["gradual_reduction"],
        ),
        monitoring_text=MONITORING_GUIDANCE_CODES.get(
            monitoring_code,
            MONITORING_GUIDANCE_CODES["default"],
        ),
    )
