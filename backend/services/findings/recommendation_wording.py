"""Assemble clinicianPrompt from sourceAction and patientApplication."""

from __future__ import annotations

import re

_SOURCE_PREFIX_PATTERNS = (
    (re.compile(r"\b(contraindicated|do not use|avoid)\b", re.I), "states that use is not recommended"),
    (re.compile(r"\bdiscontinue\b", re.I), "states that discontinuation should be considered"),
    (re.compile(r"\bnot recommended\b", re.I), "states that use is not recommended"),
    (re.compile(r"\bmonitor\b", re.I), "recommends monitoring"),
    (re.compile(r"\breduce\b|\blimit\b|\blower\b", re.I), "recommends dose review"),
)


def _source_verb_phrase(source_action: str) -> str:
    for pattern, phrase in _SOURCE_PREFIX_PATTERNS:
        if pattern.search(source_action):
            return phrase
    return "states"


def build_clinician_prompt(source_action: str, patient_application: str) -> str:
    """
    Build recommendation prose from source language + patient-specific application.

    Never select from a static template list — the sentence is composed from the
    two input fields per the constitution recommendation wording policy.
    """
    action = (source_action or "").strip().rstrip(".")
    application = (patient_application or "").strip().rstrip(".")
    if not action and not application:
        return "Insufficient source evidence to support a clinician recommendation."

    if action and application:
        verb = _source_verb_phrase(action)
        return (
            f"The authoritative source {verb}: {action}. "
            f"For this patient, {application}. "
            "Review whether this guidance applies and what action is appropriate."
        )

    if action:
        verb = _source_verb_phrase(action)
        return (
            f"The authoritative source {verb}: {action}. "
            "Review whether this guidance applies to this patient."
        )

    return (
        f"For this patient, {application}. "
        "Review whether action is appropriate based on the cited source."
    )


def infer_recommendation_type(source_action: str) -> str:
    lower = (source_action or "").lower()
    if any(term in lower for term in ("contraindicated", "do not use", "avoid use")):
        return "avoid"
    if "discontinue" in lower or "stop" in lower:
        return "discontinue_consideration"
    if any(term in lower for term in ("reduce", "lower", "limit", "dose")):
        return "dose_review"
    if "monitor" in lower:
        return "monitor"
    if "alternative" in lower or "consider" in lower:
        return "alternative_consideration"
    if "review" in lower:
        return "review"
    return "informational"
